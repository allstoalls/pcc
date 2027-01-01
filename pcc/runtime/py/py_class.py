"""pcc-Python runtime ported from the removed C file py_class.c.

Public ``PyClassObject``, ``PyClassMethod``, ``PyInstanceObject``, descriptor,
header, flag, and type-tag ABI values come from the generated
``py_abi_constants`` module. Numeric copies do not belong in this prose: the
C headers and generator are the layout authority.

Notes on int width: py_class_new / py_instance_get_field / py_instance_
set_field / py_instance_setattr / py_isinstance use int32 in their C
ABI. pcc-Python's int → i64 default applies inside the function body
for arithmetic / comparison (auto-sext) but NOT for direct user-helper
calls. So we keep i32 args (via `: int` which the ABI forces to i32),
inline most logic, and only call extern (C) helpers where the C side
handles its own int width.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_CLASS_ATTRS_EXPOSED,
    PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_FLAG_CLASS_SLOTS_ONLY,
    PY_FLAG_SET_FROZEN,
    PY_FLAG_TUPLE_BOUND_SIGNATURE,
    PY_FLAG_FUNC_BUILTIN,
    PY_FLAG_FUNC_NATIVE_MEMBER,
    PY_TYPE_NONE,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_FLAG_FUNC_TRANSPARENT_CALL,
    C_POINTER_SIZE,
    PYCLASSMETHOD_FUNC_OFFSET,
    PYCLASSMETHOD_NAME_HASH_OFFSET,
    PYCLASSMETHOD_NAME_LENGTH_OFFSET,
    PYCLASSMETHOD_NAME_OFFSET,
    PYCLASSMETHOD_SIZE,
    PYCLASSMETHODOBJECT_FUNC_OFFSET,
    PYCLASSMETHODOBJECT_SIZE,
    PYCLASSOBJECT_ATTRS_OFFSET,
    PYCLASSOBJECT_BASES_OFFSET,
    PYCLASSOBJECT_DEL_METHOD_OFFSET,
    PYCLASSOBJECT_FIELD_NAMES_OFFSET,
    PYCLASSOBJECT_INSTANCE_SIZE_OFFSET,
    PYCLASSOBJECT_METACLASS_OFFSET,
    PYCLASSOBJECT_METHODS_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYCLASSOBJECT_N_BASES_OFFSET,
    PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_METHODS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
    PYINSTANCEOBJECT_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_GC_MALLOC_ALLOC,
    PY_FLAG_IMMORTAL,
    PY_FLAG_PROPERTY_GETTER_DOC,
    PYPROPERTYOBJECT_DOC_OFFSET,
    PYPROPERTYOBJECT_FDEL_OFFSET,
    PYPROPERTYOBJECT_FGET_OFFSET,
    PYPROPERTYOBJECT_FSET_OFFSET,
    PYPROPERTYOBJECT_SIZE,
    PYSTATICMETHODOBJECT_FUNC_OFFSET,
    PYSTATICMETHODOBJECT_SIZE,
    PY_TYPE_BOOL,
    PY_TYPE_WEAKREF,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_DICT,
    PY_TYPE_EXC,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_VALUEBOX,
)
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    call_ptr1,
    call_ptr2,
    call_ptr3,
    call_ptr4,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_i64_array,
    define_global_null_ptr_array,
    define_global_ptr_null,
    define_thread_local_i32,
    define_thread_local_ptr_null,
    free,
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
    malloc,
    memcpy,
    memmove,
    logical_shift_right_i64,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    realloc,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
)

py_class_special_thread_exit = extern("py_class_special_thread_exit", (), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_annotations_missing = extern("py_annotations_missing", (c_ptr, c_ptr), c_ptr)
py_annotations_name = extern("py_annotations_name", (c_ptr,), c_int64)
py_import_attributes_missing = extern("py_import_attributes_missing", (c_ptr,), c_int64)
py_annotations_store = extern("py_annotations_store", (c_ptr, c_ptr, c_ptr, c_int64), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_exception_new_args = extern("py_exception_new_args", (c_ptr, c_ptr), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_resolve_root_slot_unlocked = extern("pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_class_assigned_init = extern("py_class_assigned_init", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_func_call_kwargs = extern("py_func_call_kwargs", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_try_vector_call_method = extern(
    "py_func_try_vector_call_method", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_namespace_member = extern("py_dict_namespace_member", (c_ptr,), c_ptr)
py_dict_subclass_getattr = extern("py_dict_subclass_getattr", (c_ptr, c_ptr), c_ptr)
py_weakref_first = extern("py_weakref_first", (c_ptr,), c_ptr)
py_func_call_bound_forward = extern("py_func_call_bound_forward", (c_ptr, c_ptr), c_ptr)
py_func_new_bound = extern(
    "py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_mark_class_namespace = extern("py_dict_mark_class_namespace", (c_ptr,), c_void)
_object_missing_attribute = extern("pcc_class_object_missing_attribute", (c_ptr, c_ptr, c_ptr), c_ptr)
py_class_annotate = extern("py_class_annotate", (c_ptr,), c_ptr)
pcc_class_set_bases = extern("pcc_class_set_bases", (c_ptr, c_ptr), c_int64)
py_class_annotations = extern("py_class_annotations", (c_ptr,), c_ptr)
py_class_annotations_key = extern("py_class_annotations_key", (c_ptr, c_int64), c_ptr)
py_class_annotations_store = extern("py_class_annotations_store", (c_ptr, c_int64, c_ptr), c_int64)
py_class_type_flags = extern("py_class_type_flags", (c_ptr,), c_int64)
py_class_type_params = extern("py_class_type_params", (c_ptr,), c_ptr)
pcc_builtin_attributes = extern("pcc_builtin_attributes", (c_ptr,), c_ptr)
pcc_class_slot_member = extern("pcc_class_slot_member", (c_ptr, c_ptr), c_ptr)
pcc_descriptor_is_attribute = extern("pcc_descriptor_is_attribute", (c_ptr,), c_int64)
pcc_descriptor_new = extern("pcc_descriptor_new", (c_int64, c_ptr), c_ptr)
pcc_class_slot_kept = extern("pcc_class_slot_kept", (c_ptr, c_ptr), c_int64)
pcc_class_slot_members_fill = extern("pcc_class_slot_members_fill", (c_ptr,), c_int64)
pcc_class_layout_members_fill = extern("pcc_class_layout_members_fill", (c_ptr,), c_int64)
pcc_is_slot_member = extern("pcc_is_slot_member", (c_ptr,), c_int64)
pcc_slot_descriptor_access = extern("pcc_slot_descriptor_access", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
pcc_slot_descriptor_kind = extern("pcc_slot_descriptor_kind", (c_ptr,), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
pcc_dict_get_name_bytes = extern("pcc_dict_get_name_bytes", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_entry_step = extern("py_dict_entry_step", (c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_int64)
pcc_class_builtin_namespace = extern("pcc_class_builtin_namespace", (c_int64,), c_ptr)
pcc_builtin_doc = extern("pcc_builtin_doc", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_class_object_namespace = extern("pcc_class_object_namespace", (), c_ptr)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int32)
py_subs_object_root = extern("py_subs_object_root", (), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_capi_value_descr_get = extern("pcc_capi_value_descr_get", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_value_descr_set = extern("pcc_capi_value_descr_set", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_value_is_data_descriptor = extern("pcc_capi_value_is_data_descriptor", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
pcc_gc_retain_plan_prepare_locked = extern(
    "pcc_gc_retain_plan_prepare_locked", (c_ptr, c_ptr), c_ptr
)
pcc_gc_retain_plan_finish = extern(
    "pcc_gc_retain_plan_finish", (c_ptr,), c_void
)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)

# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_exc_builtin_class_if_made = extern("py_exc_builtin_class_if_made", (c_int64,), c_ptr)
py_exc_layout_count = extern("py_exc_layout_count", (c_ptr,), c_int64)
py_exc_has_member = extern("py_exc_has_member", (c_ptr, c_ptr), c_int64)
py_exc_state_attr = extern("py_exc_state_attr", (c_ptr, c_ptr), c_ptr)
py_exc_dict = extern("py_exc_dict", (c_ptr, c_int64), c_ptr)
py_exc_state_setattr = extern("py_exc_state_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_member_family = extern("py_exc_member_family", (c_ptr,), c_int64)
py_exc_new_with_class = extern("py_exc_new_with_class", (c_ptr, c_ptr), c_ptr)
py_exc_set_args = extern("py_exc_set_args", (c_ptr, c_ptr), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr_if_empty = extern(
    "pcc_gc_store_field_ptr_if_empty", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_container_lock_drain = extern("pcc_container_lock_drain", (), c_void)
pcc_container_lock_pair = extern("pcc_container_lock_pair", (c_ptr, c_ptr), c_void)
pcc_container_unlock_pair = extern("pcc_container_unlock_pair", (c_ptr, c_ptr), c_void)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)
pcc_gc_granule_is_object_start = extern("pcc_gc_granule_is_object_start", (c_ptr,), c_int64)
pcc_gc_retain_alone = extern("pcc_gc_retain_alone", (c_ptr,), c_int64)
pcc_gc_store_alone = extern("pcc_gc_store_alone", (c_ptr, c_ptr), c_int64)
pcc_attribute_error_context = extern("pcc_attribute_error_context", (c_ptr, c_ptr), c_void)
pcc_func_call_one = extern("pcc_func_call_one", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_func_call_two = extern("pcc_func_call_two", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_obj_getattr_by_record = extern("pcc_obj_getattr_by_record", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_obj_load_method_by_record = extern("pcc_obj_load_method_by_record", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_obj_method_has_native_entry_by_record = extern(
    "pcc_obj_method_has_native_entry_by_record", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_obj_setattr_by_record = extern("pcc_obj_setattr_by_record", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_dict_name_value_alone = extern("pcc_dict_name_value_alone", (c_ptr, c_ptr, c_int64, c_int64, c_ptr), c_int64)
pcc_capi_held_value = extern("pcc_capi_held_value", (c_ptr, c_int64), c_ptr)
pcc_cached_name_key = extern("pcc_cached_name_key", (c_ptr,), c_ptr)
pcc_dict_place_of_name = extern("pcc_dict_place_of_name", (c_ptr, c_ptr), c_int64)
pcc_dict_value_at_place = extern("pcc_dict_value_at_place", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_dict_lacks_name = extern("pcc_dict_lacks_name", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_dataclass_doc = extern("py_dataclass_doc", (c_ptr,), c_ptr)
pcc_dataclass_fields = extern("pcc_dataclass_fields", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_new_checked = extern("pcc_capi_new_checked", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_exception_allocator = extern("pcc_capi_exception_allocator", (c_ptr,), c_ptr)
py_cleanup_one_root_preserving_exception = extern(
    "py_cleanup_one_root_preserving_exception", (c_ptr,), c_void,
)
py_str_join = extern("py_str_join", (c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_function_set_self = extern("pcc_function_set_self", (c_ptr, c_ptr), c_int64)
py_obj_generic_setattr = extern("py_obj_generic_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_func_try_vector_call_method_roots = extern(
    "py_func_try_vector_call_method_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_ptr
)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_class_lacks_special = extern("pcc_class_lacks_special", (c_ptr, c_int64), c_int64)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_store_ptr_plan_init = extern(
    "pcc_gc_store_ptr_plan_init", (c_ptr, c_ptr, c_int64), c_void
)
pcc_gc_store_ptr_plan_commit_locked = extern(
    "pcc_gc_store_ptr_plan_commit_locked", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_store_ptr_plan_finish = extern("pcc_gc_store_ptr_plan_finish", (c_ptr,), c_void)
py_obj_sorted_slots = extern(
    "py_obj_sorted_slots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64
)
py_tuple_from_list = extern("py_tuple_from_list", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_str_concat_parts = extern("py_str_concat_parts", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_set_items = extern("py_set_items", (c_ptr,), c_ptr)
py_set_len = extern("py_set_len", (c_ptr,), c_int64)
py_set_new = extern("py_set_new", (), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)

# Helpers of the other py_class modules.
_super_raise_message = extern("pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
_super_proxy_getattr = extern("pcc_class_super_proxy_getattr", (c_ptr, c_ptr), c_ptr)
_property_raise_missing = extern("pcc_class_property_raise_missing", (c_ptr, c_ptr, c_ptr), c_void)
_object_namespace_mutex = extern("pcc_class_object_namespace_mutex", (), c_ptr)
_object_new_ref = extern("pcc_class_object_new_ref", (c_ptr,), c_ptr)
_object_overrides = extern("pcc_class_object_overrides", (c_ptr, c_ptr), c_int64)
_type_method_name = extern("pcc_class_type_method_name", (c_ptr,), c_int64)
_type_namespace_get = extern("pcc_class_type_namespace_get", (c_ptr,), c_ptr)
_object_typed_error = extern("pcc_class_object_typed_error", (c_ptr, c_ptr, c_ptr), c_ptr)
_is_c_object = extern("pcc_class_is_c_object", (c_ptr,), c_int64)
_object_member_name = extern("pcc_class_object_member_name", (c_ptr,), c_int64)
_object_namespace_get = extern("pcc_class_object_namespace_get", (c_ptr,), c_ptr)
_names_contain = extern("pcc_class_names_contain", (c_ptr, c_ptr), c_int64)
_builtin_base_names = extern("pcc_class_builtin_base_names", (c_ptr,), c_ptr)
_builtin_namespace_names = extern("pcc_class_builtin_namespace_names", (c_int64,), c_ptr)
_exception_namespace_tag = extern("pcc_class_exception_namespace_tag", (c_int64,), c_int64)
_builtin_namespace_index = extern("pcc_class_builtin_namespace_index", (c_ptr,), c_int64)
_container_namespace_index = extern("pcc_class_container_namespace_index", (c_ptr,), c_int64)
_member_decimal = extern("pcc_class_member_decimal", (c_ptr, c_int64), c_ptr)
_member_tag = extern("pcc_class_member_tag", (c_ptr,), c_int64)
_builtin_namespace_get = extern("pcc_class_builtin_namespace_get", (c_int64, c_ptr), c_ptr)
_builtin_mro_member = extern("pcc_class_builtin_mro_member", (c_ptr, c_ptr, c_int64), c_ptr)
_class_has_container_base = extern("pcc_class_has_container_base", (c_ptr, c_int64), c_int64)
py_dict_check = extern("py_dict_check", (c_ptr,), c_int64)
_super_mro_index = extern("pcc_class_super_mro_index", (c_ptr, c_ptr), c_int64)
_class_mro_holds = extern("pcc_class_mro_holds", (c_ptr, c_ptr), c_int64)
pcc_class_object_overrides = extern("pcc_class_object_overrides", (c_ptr, c_ptr), c_int64)
py_class_new = extern("py_class_new", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
_class_new_from_objects = extern("pcc_class_new_from_objects", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_class_mark_exception_subclass = extern("py_class_mark_exception_subclass", (c_ptr,), c_void)
_abc_text = extern("pcc_class_abc_text", (c_ptr,), c_ptr)
_abc_set_abstract_flag = extern("pcc_class_abc_set_abstract_flag", (c_ptr, c_int64), c_void)
_special_open = extern("pcc_class_special_open", (c_ptr, c_ptr, c_ptr), c_int64)
_special_error = extern("pcc_class_special_error", (c_ptr,), c_int64)
_special_copy = extern("pcc_class_special_copy", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
_special_adopt = extern("pcc_class_special_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_special_drop = extern("pcc_class_special_drop", (c_ptr, c_ptr, c_int64), c_void)
_special_close = extern("pcc_class_special_close", (c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_void)
_special_name_equal = extern("pcc_class_special_name_equal", (c_ptr, c_ptr, c_int64), c_int64)
_special_tuple_item = extern("pcc_class_special_tuple_item", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64)
_special_tuple_new = extern("pcc_class_special_tuple_new", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
_special_publish = extern("pcc_class_special_publish", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_special_call_slots = extern("py_obj_special_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
_special_method_name = extern("pcc_class_special_method_name", (c_int64,), c_ptr)
_class_special_selection = extern("pcc_class_special_selection", (c_ptr, c_int64), c_ptr)
py_str_subclass_new = extern("py_str_subclass_new", (c_ptr, c_ptr, c_ptr), c_ptr)
_dir_adopt = extern("pcc_class_dir_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_class_is_module_locked = extern("pcc_class_is_module_locked", (c_ptr,), c_int64)
_number_new_type_error = extern("pcc_class_number_new_type_error", (c_int64, c_ptr, c_int64), c_ptr)
_new_receiver_error = extern("pcc_class_new_receiver_error", (c_ptr, c_ptr, c_int64), c_ptr)
_class_slot_field = extern("pcc_class_slot_field", (c_ptr, c_ptr), c_ptr)
py_frozenset_new = extern("py_frozenset_new", (), c_ptr)
py_frozenset_from_iterable = extern("py_frozenset_from_iterable", (c_ptr,), c_ptr)
_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
py_tuple_from_splat = extern("py_tuple_from_splat", (c_ptr,), c_ptr)
py_native_member_owner = extern("py_native_member_owner", (c_ptr,), c_ptr)
py_mappingproxy_new = extern("py_mappingproxy_new", (c_ptr,), c_ptr)
_builtin_member_code = extern("pcc_class_builtin_member_code", (c_ptr, c_ptr), c_int64)
_builtin_member = extern("pcc_class_builtin_member", (c_ptr, c_ptr, c_int64), c_ptr)

# As in the other py_class modules (tests/python/test_py_class_modules.py).
_SLOT_FIELDS_CLASS_FLAG = 134217728
# frozenset's py_builtin_type_class_tag: a set object, it has no tag of its own.
_FROZENSET_CLASS_TAG = -6
# The native namespace of property; staticmethod's and classmethod's follow.
_DESCRIPTOR_NAMESPACE = 14
_EXCEPTION_SUBCLASS_CLASS_FLAG = 16777216
_SPECIAL_SETATTR = 13
_SPECIAL_DELATTR = 14
_SELECTS_NOTHING = 1
_SELECTS_FUNCTION = 2
_MODULE_GETATTR_MODULE = 1
_MODULE_GETATTR_HOOK = 2
_MODULE_GETATTR_NAME = 3
_MODULE_GETATTR_ARGS = 4


# Number of classes that ever had ``__del__`` installed (class body or a later
# ``cls.__del__ = f``).  Never decremented: a stale nonzero count only costs
# the lookup.  ``py_user_del_dispatch`` skips its per-dealloc MRO walk while
# this is zero -- the common program, and every pcc1 compile.
define_global_i32("pcc_class_del_defined_count", 0)
define_global_i64("pcc_object_new_cache_mutex_bits", 0)
_ABSTRACT_CLASS_FLAG = 268435456

# The two abc classes are immortal. Publish only after initialization.
define_global_i64("pcc_abc_class_bits", 0)
define_global_i64("pcc_abc_metaclass_bits", 0)

# object's members (CPython vars(object)): built once, scheduler-rooted.
define_global_ptr_null("pcc_object_namespace")
define_global_i32("pcc_object_namespace_registered", 0)
define_global_i64("pcc_object_namespace_mutex_bits", 0)
# The members of type (_type_namespace_get); the mutex is object's.
define_global_ptr_null("pcc_type_namespace")
define_global_i32("pcc_type_namespace_registered", 0)

# The builtin bases' native namespaces (BaseException, KeyError, dict, list, set).
define_global_ptr_null("pcc_exception_namespace")
define_global_ptr_null("pcc_keyerror_namespace")
define_global_ptr_null("pcc_dict_namespace")
define_global_ptr_null("pcc_list_namespace")
define_global_ptr_null("pcc_set_namespace")
define_global_ptr_null("pcc_oserror_namespace")
define_global_ptr_null("pcc_importerror_namespace")
define_global_ptr_null("pcc_attributeerror_namespace")
define_global_ptr_null("pcc_nameerror_namespace")
define_global_ptr_null("pcc_syntaxerror_namespace")
define_global_ptr_null("pcc_stopiteration_namespace")
define_global_ptr_null("pcc_systemexit_namespace")
define_global_ptr_null("pcc_frozenset_namespace")
define_global_null_ptr_array("pcc_descriptor_namespaces", 3)
define_global_null_ptr_array("pcc_unicode_error_namespaces", 3)
define_global_i32("pcc_builtin_namespaces_registered", 0)
define_global_i32("pcc_class_construct_owned_frame_map", 5)
define_global_i32("pcc_class_construct_borrowed_frame_map", -2)

# Every finished class, oldest first, for type.__subclasses__. The entries are
# addresses, not owners: py_class_dealloc takes a class out before its memory
# goes. The graph lock guards the array, its count and its capacity.
define_global_ptr_null("pcc_class_list")
define_global_i64("pcc_class_list_count", 0)
define_global_i64("pcc_class_list_capacity", 0)


# Helpers below take only ptrs / cstrs (no int args). They can be
# called from i32-param functions because pcc-Python doesn't need to
# sext anything at the call boundary.
@c_abi_export("pcc_class_require_result")
def _class_require_result(result, helper_name, message):
    if ptr_is_null(result) != 0:
        py_runtime_error_if_unset(helper_name, message)
    return result


@c_abi_export("pcc_class_object_root")
def _object_root():
    # The substrate owns the canonical root's identity, flags and lifetime.
    return py_subs_object_root()


@c_abi_export("pcc_class_ptr_can_have_header")
def _ptr_can_have_header(o) -> bool:
    return pcc_gc_pointer_is_managed(o) != 0


@c_abi_export("pcc_class_ptr_is_class_of_validated_instance")
def _ptr_is_class_of_validated_instance(cls) -> bool:
    """`_ptr_is_class` without the provenance probe, for a class pointer that
    came out of an already-validated instance's `cls` slot.

    The caller has just proved `o` is a managed object whose type tag says
    instance.  `py_instance_new` only ever stores a validated class there, the
    slot holds a counted reference (py_instance_dealloc releases it last) -- so
    reading this header is safe on the strength of the instance being valid.  Probing again cost a second lock plus hash probe on
    the hottest path in the runtime: every attribute access and method dispatch
    ran `_ptr_is_instance`, which paid the probe once for the instance and once
    more for its class.

    Note what this does NOT protect against either way: a stray over-release
    that frees the class and lets the address be reused answers "managed" from
    the index too (see the self-host over-release notes in AGENTS.md).  The
    probe was not buying safety against that; it only excluded a genuinely
    foreign pointer, which this slot cannot hold.  The relocation read is kept.
    """
    cls = cls
    if ptr_is_null(cls) != 0:
        return False
    return load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS


@c_abi_export("pcc_class_ptr_is_class")
def _ptr_is_class(o) -> bool:
    o = o
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS


@c_abi_export("pcc_class_note_class_defines_del")
def _note_class_defines_del() -> None:
    n: int = load_i32(global_addr("pcc_class_del_defined_count"), 0)
    store_i32(global_addr("pcc_class_del_defined_count"), 0, n + 1)


# PYCLASSOBJECT_STORE_HOOKS_OFFSET says what may come between ``self.x`` and
# the slot of field ``x``. _STORES_MAY_HOOK: a class in the MRO defines
# ``__setattr__`` or ``__delattr__``. _FIELD_MAY_BE_DESCRIPTOR: one of them
# holds a data descriptor, such as a property, under the name of a field, or
# defines ``__getattribute__``.
# _HAS_DATA_DESCRIPTOR: one holds some data descriptor, so a subclass looks for
# the names of its new fields. _HAS_SUBCLASS: the class is a base. The bits
# 16 to 64 belong to py_match_runtime.py, 256 and 512 to py_weakref_type.py.
# The _FIELDS_OPEN (1024) of py_class_create.py allows a subclass with another
# order of the fields, its _BASES_OPEN (4096) an assignment to ``__bases__``.
# _ANSWERS_CLASS: the class itself defines ``__class__`` or
# ``__getattribute__``, so an instance may claim another class than its own.
# The six bits from 16 on belong to isinstance (py_obj_ops_dispatch.py).
#
# A subclass takes the other bits from its bases when it is made. Both writers
# update one word, so one of them sees the other. A bit only says that the
# class has to be asked: a removed hook or descriptor leaves it set, and the
# lookup finds nothing.
#
# pcc_class_store_hooks holds the two MAY bits that any class has, so most
# field accesses check one word. Its next byte holds those that a base got
# after a subclass was made. They cannot reach the subclass, so they speak for
# every class. The field accesses spell the masks as numbers: a module constant
# is a load here.
_STORES_MAY_HOOK = 1
_HAS_SUBCLASS = 2
_FIELD_MAY_BE_DESCRIPTOR = 4
_HAS_DATA_DESCRIPTOR = 8
_ANSWERS_CLASS = 128
_LATE_STORE_HOOKS_SHIFT = 8
define_global_i32("pcc_class_store_hooks", 0)
define_global_i32("pcc_class_answers_class", 0)


@c_abi_export("pcc_class_answers_dunder_class")
def _answers_dunder_class(cls) -> int:
    """Whether reading ``__class__`` of an instance of ``cls`` may give
    something else than ``cls``."""
    if load_i32(global_addr("pcc_class_answers_class"), 0) == 0 or ptr_is_null(cls) != 0:
        return 0
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if (load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET) & _ANSWERS_CLASS) != 0:
            return 1
        index = index + 1
    return 0


@c_abi_export("pcc_class_note_class_store_hook")
def _note_class_store_hook(cls, name, describes: int) -> None:
    """``cls.name`` is about to be written; ``describes`` is 1 for a data
    descriptor."""
    flags: int = 0
    if _strs_eq(name, cstr("__setattr__")) != 0 or _strs_eq(name, cstr("__delattr__")) != 0:
        flags = _STORES_MAY_HOOK
    elif ((_strs_eq(name, cstr("__class__")) != 0 or _strs_eq(name, cstr("__getattribute__")) != 0)
            and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0):
        atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _ANSWERS_CLASS, "acq_rel")
        store_i32(global_addr("pcc_class_answers_class"), 0, 1)
        if _strs_eq(name, cstr("__getattribute__")) != 0:
            # It answers for every field, as a descriptor does for one.
            flags = _FIELD_MAY_BE_DESCRIPTOR
    if flags == 0 and describes != 0:
        flags = _HAS_DATA_DESCRIPTOR
        if _lookup_field_index(cls, name) >= 0:
            flags = _HAS_DATA_DESCRIPTOR | _FIELD_MAY_BE_DESCRIPTOR
    if flags == 0:
        return
    previous: int = atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, flags, "acq_rel")
    seen: int = flags & (_STORES_MAY_HOOK | _FIELD_MAY_BE_DESCRIPTOR)
    # A subclass can have the field that this class does not have.
    late: int = _STORES_MAY_HOOK if flags == _STORES_MAY_HOOK else _FIELD_MAY_BE_DESCRIPTOR
    if (previous & (late | _HAS_SUBCLASS)) == _HAS_SUBCLASS:
        seen = seen | (late << _LATE_STORE_HOOKS_SHIFT)
    if seen != 0:
        atomic_rmw_i32("or", global_addr("pcc_class_store_hooks"), 0, seen, "release")


def _class_store_flags(cls) -> int:
    seen: int = load_i32(global_addr("pcc_class_store_hooks"), 0)
    if seen == 0:
        return 0
    return load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) | (seen >> _LATE_STORE_HOOKS_SHIFT)


def _class_may_hook_stores(cls) -> int:
    return _class_store_flags(cls) & _STORES_MAY_HOOK


def _gc_backend_selected_fast() -> int:
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        return pcc_gc_backend()
    return load_i32(global_addr("pcc_gc_backend_selected"), 0)


def _fields_lock_themselves() -> int:
    """py_obj's rule for instance fields: their owner's container lock when
    the collector fixed GC0 without the probe (one word, set once), the
    graph lock otherwise. Readers here and writers there decide alike."""
    return load_i32(global_addr("pcc_gc_list_container_mode"), 0)


@c_abi_export("pcc_class_ptr_is_instance")
def _ptr_is_instance(o) -> bool:
    o = o
    if not _ptr_can_have_header(o):
        return False
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE:
        if tag < PY_TYPE_USER_CLASS_START:
            return False
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return False
    return _ptr_is_class_of_validated_instance(cls)


def _class_note_borrowed_metadata_store(cls, value) -> None:
    _class_note_borrowed_metadata_slot_store(cls, null(), value)


def _class_note_borrowed_metadata_slot_store(cls, slot, value) -> None:
    if not _ptr_is_class(cls):
        return


@c_abi_export("pcc_class_strs_eq")
def _strs_eq(a, b) -> int:
    if ptr_eq(a, b) != 0:
        return 1
    if ptr_is_null(a) != 0:
        return 0
    if ptr_is_null(b) != 0:
        return 0
    a0: int = load_i8(a, 0) & 0xFF
    b0: int = load_i8(b, 0) & 0xFF
    if a0 != b0:
        return 0
    if a0 == 0:
        return 1
    a1: int = load_i8(a, 1) & 0xFF
    b1: int = load_i8(b, 1) & 0xFF
    if a1 != b1:
        return 0
    if a1 == 0:
        return 1
    # One pass, comparing terminators, instead of strlen(a) + strlen(b) + a
    # bounded byte loop.  Those three walked the name up to three times for
    # every method and every field on every attribute access; one pass, as
    # strcmp would do it.  Exactly
    # equivalent: unequal lengths are caught when one side reaches its NUL
    # while the other has not, and equal-length strings are decided at the
    # first differing byte or at the shared terminator.  Bytes 0 and 1 are
    # already known equal and nonzero, so the scan resumes at index 2.
    result: int = -1
    i: int = 2
    while result < 0:
        ca: int = load_i8(a, i) & 0xFF
        cb: int = load_i8(b, i) & 0xFF
        if ca != cb:
            result = 0
        elif ca == 0:
            result = 1
        else:
            i = i + 1
    return result


@c_abi_export("pcc_class_method_name_signature")
def _method_name_signature(name, out) -> None:
    """Write the hash and length without allocating a Python result tuple."""
    value: int = 2166136261
    length: int = 0
    while True:
        char: int = load_i8(name, length) & 0xFF
        if char == 0:
            store_i32(out, 0, value)
            store_i32(out, 4, length & 0xFFFFFFFF)
            return
        value = ((value ^ char) * 16777619) & 0xFFFFFFFF
        length = length + 1


def _cstr_is_dunder_name(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 8:
        return 0
    if load_i8(s, 2) != 110:
        return 0
    if load_i8(s, 3) != 97:
        return 0
    if load_i8(s, 4) != 109:
        return 0
    if load_i8(s, 5) != 101:
        return 0
    if load_i8(s, 6) != 95:
        return 0
    if load_i8(s, 7) != 95:
        return 0
    return 1


def _cstr_is_dunder_mro(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 7:
        return 0
    if load_i8(s, 2) != 109:
        return 0
    if load_i8(s, 3) != 114:
        return 0
    if load_i8(s, 4) != 111:
        return 0
    if load_i8(s, 5) != 95:
        return 0
    if load_i8(s, 6) != 95:
        return 0
    return 1


def _cstr_is_dunder_class(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 9:
        return 0
    if load_i8(s, 2) != 99:
        return 0
    if load_i8(s, 3) != 108:
        return 0
    if load_i8(s, 4) != 97:
        return 0
    if load_i8(s, 5) != 115:
        return 0
    if load_i8(s, 6) != 115:
        return 0
    if load_i8(s, 7) != 95:
        return 0
    if load_i8(s, 8) != 95:
        return 0
    return 1


def _cstr_is_dunder_dict(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 8:
        return 0
    if load_i8(s, 2) != 100:
        return 0
    if load_i8(s, 3) != 105:
        return 0
    if load_i8(s, 4) != 99:
        return 0
    if load_i8(s, 5) != 116:
        return 0
    if load_i8(s, 6) != 95:
        return 0
    if load_i8(s, 7) != 95:
        return 0
    return 1


@c_abi_export("pcc_class_dict_base")
def _class_dict_base(cls):
    """The builtin dict type of a dict subclass, NULL for any other class."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) == 0:
        return null()
    return global_load_ptr("pcc_type_cls_dict")


@c_abi_export("pcc_class_dict_defines")
def _dict_defines(name) -> int:
    """Whether dict's native namespace has ``name``. No class after dict in an
    MRO answers such a name: a search that finds none before dict ends there
    empty, and its caller goes on to dict's own member."""
    return _names_contain(_builtin_namespace_names(2), name)


def _exception_defines(cls, name) -> int:
    """Whether BaseException's native namespace has ``name`` and ``cls`` is an
    exception class of the program. As for dict, a search for such a name ends
    at the first builtin exception class that has it: a mixin after it in the
    MRO does not replace its __init__ or __str__."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _EXCEPTION_SUBCLASS_CLASS_FLAG) == 0:
        return 0
    return _names_contain(_builtin_namespace_names(0), name)


@c_abi_export("pcc_class_exception_answers")
def _exception_answers(m, name) -> int:
    """Whether MRO entry ``m`` is a builtin exception class with ``name``."""
    if ptr_is_null(m) != 0 or (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return 0
    index: int = _builtin_namespace_index(m)
    if _exception_namespace_tag(index) < 0:
        return 0
    return _names_contain(_builtin_namespace_names(index), name)


@c_abi_export("pcc_class_lookup_in_mro")
def _class_lookup_in_mro(cls, name):
    signature = stack_alloc(8)
    _method_name_signature(name, signature)
    name_hash: int = load_i32(signature, 0) & 0xFFFFFFFF
    name_length: int = load_i32(signature, 4)
    n_mro_i32: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    # A list or set subclass: that builtin's MRO entry answers from its
    # native namespace, after every class before it.
    container: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS
    dict_base = _class_dict_base(cls)
    exception: int = _exception_defines(cls, name)
    i: int = 0
    while i < n_mro_i32:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, i * 8))
        if ptr_is_null(dict_base) == 0 and ptr_eq(m, dict_base) != 0 and _dict_defines(name) != 0:
            return null()
        if exception != 0 and _exception_answers(m, name) != 0:
            return null()
        namespace: int = _container_namespace_index(m) if container != 0 else -1
        if namespace >= 0:
            member = _builtin_namespace_get(namespace, name)
            if ptr_is_null(member) == 0:
                # The published namespace keeps its members alive.
                py_decref(member)
                if pcc_is_slot_member(member) != 0:
                    return null()  # _class_attr_lookup_in_mro has it.
                return member
        elif ptr_is_null(m) == 0:
            n_methods_i32: int = load_i32(m, PYCLASSOBJECT_N_METHODS_OFFSET)
            methods = load_ptr(m, PYCLASSOBJECT_METHODS_OFFSET)
            j: int = 0
            while j < n_methods_i32:
                m_off: int = j * PYCLASSMETHOD_SIZE
                if load_i32(methods, m_off + PYCLASSMETHOD_NAME_LENGTH_OFFSET) == name_length:
                    stored_hash: int = load_i32(
                        methods, m_off + PYCLASSMETHOD_NAME_HASH_OFFSET
                    ) & 0xFFFFFFFF
                    if stored_hash == name_hash:
                        m_name = load_ptr(methods, m_off + PYCLASSMETHOD_NAME_OFFSET)
                        if _strs_eq(m_name, name) != 0:
                            return load_ptr(methods, m_off + PYCLASSMETHOD_FUNC_OFFSET)
                j = j + 1
        i = i + 1
    return null()


@c_abi_export("pcc_class_lookup_field_index")
def _lookup_field_index(cls, name):
    if not _ptr_is_class(cls):
        return -1
    if ptr_is_null(name) != 0:
        return -1
    n_fields_i32: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    field_names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    if ptr_is_null(field_names) != 0:
        return -1
    # Only the large immutable layouts have a private appended index.
    if 64 <= n_fields_i32 and n_fields_i32 <= 0x1FFFFFFF:
        return _indexed_field_lookup(field_names, n_fields_i32, name)
    i: int = 0
    while i < n_fields_i32:
        fn = load_ptr(field_names, i * C_POINTER_SIZE)
        # print("  field[" + str(i) + "]=" + str(fn))
        if _strs_eq(fn, name) != 0:
            return i
        i = i + 1
    return -1


@c_abi_export("pcc_class_attr_cache_epoch")
def _class_attr_cache_epoch() -> int:
    return atomic_load_i32(
        global_addr("py_class_attr_cache_epoch"), 0, "acquire"
    )


@c_abi_export("pcc_class_bump_class_attr_cache_epoch")
def _bump_class_attr_cache_epoch() -> None:
    atomic_rmw_i32(
        "add", global_addr("py_class_attr_cache_epoch"), 0, 1, "release"
    )


@c_abi_export("py_class_attrs_dict")
def py_class_attrs_dict(cls, create: int):
    if not _ptr_is_class(cls):
        return null()
    cls = cls
    attrs = pcc_gc_load_ptr(cls, ptr_add(cls, PYCLASSOBJECT_ATTRS_OFFSET))
    if ptr_is_null(attrs) != 0 and create != 0:
        created = py_dict_new()
        if ptr_is_null(created) != 0:
            return null()
        py_dict_mark_class_namespace(created)
        pcc_gc_store_ptr(cls, ptr_add(cls, PYCLASSOBJECT_ATTRS_OFFSET), created)
        py_decref(created)
        attrs = pcc_gc_load_ptr(cls, ptr_add(cls, PYCLASSOBJECT_ATTRS_OFFSET))
    if ptr_is_null(attrs) == 0 and create != 0:
        # Exposing this mutable dict can later install a descriptor without
        # going through py_class_setattr_raw. Retire field-lookup proofs the
        # first time it is handed out, before a caller can mutate it. Class
        # creation already writes __doc__, so this is not tied to creating
        # the dict.
        previous: int = atomic_rmw_i32(
            "or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_CLASS_ATTRS_EXPOSED, "acq_rel"
        )
        if (previous & PY_FLAG_CLASS_ATTRS_EXPOSED) == 0:
            _bump_class_attr_cache_epoch()
    return attrs


@c_abi_export("py_classmethod_new")
def py_classmethod_new(func):
    if ptr_is_null(func) != 0:
        return null()
    descriptor = pcc_gc_alloc(PYCLASSMETHODOBJECT_SIZE, PY_TYPE_CLASSMETHOD, 0)
    if ptr_is_null(descriptor) != 0:
        return null()
    store_ptr(descriptor, PYCLASSMETHODOBJECT_FUNC_OFFSET, null())
    pcc_gc_store_ptr(
        descriptor,
        ptr_add(descriptor, PYCLASSMETHODOBJECT_FUNC_OFFSET),
        func,
    )
    py_gc_track(descriptor)
    return descriptor


@c_abi_export("py_staticmethod_new")
def py_staticmethod_new(func):
    if ptr_is_null(func) != 0:
        return null()
    descriptor = pcc_gc_alloc(PYSTATICMETHODOBJECT_SIZE, PY_TYPE_STATICMETHOD, 0)
    if ptr_is_null(descriptor) != 0:
        return null()
    store_ptr(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET, null())
    pcc_gc_store_ptr(
        descriptor, ptr_add(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET), func
    )
    py_gc_track(descriptor)
    return descriptor


@c_abi_export("py_property_new")
def py_property_new(fget, fset, fdel):
    return py_property_new_doc(fget, fset, fdel, null())


@c_abi_export("py_property_new_doc")
def py_property_new_doc(fget, fset, fdel, doc):
    """``property(fget, fset, fdel, doc)``, NEW; NULL and None both leave an
    argument out.

    Without a doc the property takes its getter's ``__doc__`` here, once,
    and PY_FLAG_PROPERTY_GETTER_DOC records that it did, as CPython's
    getter_doc does.
    """
    descriptor = pcc_gc_alloc(PYPROPERTYOBJECT_SIZE, PY_TYPE_PROPERTY, 0)
    if ptr_is_null(descriptor) != 0:
        return null()
    store_ptr(descriptor, PYPROPERTYOBJECT_FGET_OFFSET, null())
    store_ptr(descriptor, PYPROPERTYOBJECT_FSET_OFFSET, null())
    store_ptr(descriptor, PYPROPERTYOBJECT_FDEL_OFFSET, null())
    store_ptr(descriptor, PYPROPERTYOBJECT_DOC_OFFSET, null())
    none_obj = global_load_ptr("py_None")
    if ptr_is_null(fget) == 0 and ptr_eq(fget, none_obj) == 0:
        pcc_gc_store_ptr(
            descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET), fget
        )
    if ptr_is_null(fset) == 0 and ptr_eq(fset, none_obj) == 0:
        pcc_gc_store_ptr(
            descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FSET_OFFSET), fset
        )
    if ptr_is_null(fdel) == 0 and ptr_eq(fdel, none_obj) == 0:
        pcc_gc_store_ptr(
            descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FDEL_OFFSET), fdel
        )
    doc_slot = ptr_add(descriptor, PYPROPERTYOBJECT_DOC_OFFSET)
    if ptr_is_null(doc) == 0 and ptr_eq(doc, none_obj) == 0:
        pcc_gc_store_ptr(descriptor, doc_slot, doc)
    # Decide from private constructor state before publishing the descriptor.
    needs_doc: int = 1 if ptr_is_null(load_ptr(doc_slot, 0)) != 0 and ptr_is_null(fget) == 0 and ptr_eq(fget, none_obj) == 0 else 0
    py_gc_track(descriptor)
    if needs_doc != 0:
        found = py_obj_getattr(fget, cstr("__doc__"))
        if ptr_is_null(found) != 0:
            # A getter without the attribute has no doc; any other error
            # fails the call.
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                py_decref(descriptor)
                return null()
            py_clear_exception()
        else:
            if ptr_eq(found, none_obj) == 0:
                # The getter can expose this tracked property via gc.get_objects().
                # Use the same transaction as public mutations and GC scanning.
                pcc_gc_store_field_ptr(descriptor, doc_slot, found)
                atomic_rmw_i32(
                    "or", descriptor, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_PROPERTY_GETTER_DOC, "relaxed"
                )
            py_decref(found)
    return descriptor


@c_abi_export("py_property_doc")
def py_property_doc(descriptor):
    """``descriptor.__doc__`` of a property, NEW: None when it has none."""
    out = stack_alloc(C_POINTER_SIZE)
    if _instance_field_load(descriptor, PYPROPERTYOBJECT_DOC_OFFSET, out) != 0:
        return null()
    doc = load_ptr(out, 0)
    if ptr_is_null(doc) != 0:
        doc = _object_new_ref(global_load_ptr("py_None"))
    return doc


@c_abi_export("py_property_set_doc")
def py_property_set_doc(descriptor, value) -> None:
    """``descriptor.__doc__ = value`` on a property; NULL deletes it, which
    leaves None, as CPython's object member does."""
    pcc_gc_store_field_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_DOC_OFFSET), value)


@c_abi_export("py_property_keep_doc")
def py_property_keep_doc(descriptor, source) -> None:
    """Finish ``descriptor``, which a class body just made from the accessors
    of ``source`` and one new accessor: it keeps the doc that ``source`` has,
    unless that was its getter's."""
    if _member_tag(source) != PY_TYPE_PROPERTY:
        return
    if (load_i32(source, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_PROPERTY_GETTER_DOC) != 0:
        return
    doc = py_property_doc(source)
    if ptr_is_null(doc) != 0:
        return
    if ptr_eq(doc, global_load_ptr("py_None")) == 0:
        py_property_set_doc(descriptor, doc)
        atomic_rmw_i32(
            "and", descriptor, PYOBJECTHEADER_FLAGS_OFFSET, ~PY_FLAG_PROPERTY_GETTER_DOC, "relaxed"
        )
    py_decref(doc)


# Each signature component keeps its own counted address lease while the
# copied bound signature is allocated. A lease on the method does not cover
# its captures, signature, vectors, or magic string recursively.
_BOUND_SIGNATURE_METHOD = 1
_BOUND_SIGNATURE_CAPTURES = 2
_BOUND_SIGNATURE_FUNCTION_CAPTURES = 3
_BOUND_SIGNATURE_SOURCE = 4
_BOUND_SIGNATURE_VECTOR = 5
_BOUND_SIGNATURE_OUTPUT_VECTOR = 6
_BOUND_SIGNATURE_ITEM = 7
_BOUND_SIGNATURE_OUTPUT = 8
_BOUND_SIGNATURE_RESULT = 12

# Status of _wrap_bound_captures: the method's first formal is *args, and its
# bound form needs pcc_instance_bound_varargs_entry.
_BOUND_SIGNATURE_VARARGS = 1


def _bound_signature_original_captures(slots, tokens) -> int:
    return _special_copy(slots, tokens, _BOUND_SIGNATURE_RESULT,
        ptr_add(slots, _BOUND_SIGNATURE_CAPTURES * C_POINTER_SIZE), 0)


def _bound_signature_finish(slots, tokens) -> int:
    if _special_tuple_new(slots, tokens, _BOUND_SIGNATURE_RESULT, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _BOUND_SIGNATURE_RESULT * C_POINTER_SIZE),
        0, load_ptr(slots, _BOUND_SIGNATURE_CAPTURES * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _BOUND_SIGNATURE_RESULT * C_POINTER_SIZE),
        1, load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE))
    return 0


def _bound_signature_prepared_projection(slots, tokens, count: int) -> int:
    """Use only a projection identical to the validated source vector tails.

    Return 1 with OUTPUT owned, 0 with OUTPUT empty on mismatch, or -1 on
    owner/pending-error failure. Old five-field signatures use the copy path.
    The pointer comparison never calls Python equality or a user descriptor.
    """
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_OUTPUT,
            _BOUND_SIGNATURE_SOURCE, 5) != 0:
        return -1
    projected = load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE)
    if not _ptr_can_have_header(projected) or (
            load_i32(projected, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE
            or py_tuple_len(projected) != 5):
        _special_drop(slots, tokens, _BOUND_SIGNATURE_OUTPUT)
        return 0
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_ITEM,
            _BOUND_SIGNATURE_OUTPUT, 0) != 0:
        return -1
    valid: int = _special_name_equal(
        load_ptr(slots, _BOUND_SIGNATURE_ITEM * C_POINTER_SIZE),
        cstr("__pcc_func_signature_v1__"), 25)
    _special_drop(slots, tokens, _BOUND_SIGNATURE_ITEM)
    if valid == 0:
        _special_drop(slots, tokens, _BOUND_SIGNATURE_OUTPUT)
        return 0
    part: int = 1
    while part <= 4:
        if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_VECTOR,
                _BOUND_SIGNATURE_SOURCE, part) != 0:
            return -1
        if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_OUTPUT_VECTOR,
                _BOUND_SIGNATURE_OUTPUT, part) != 0:
            return -1
        source = load_ptr(slots, _BOUND_SIGNATURE_VECTOR * C_POINTER_SIZE)
        target = load_ptr(slots, _BOUND_SIGNATURE_OUTPUT_VECTOR * C_POINTER_SIZE)
        valid = 0
        if _ptr_can_have_header(target) and (
                load_i32(target, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE
                and py_tuple_len(target) == count - 1):
            valid = 1
            index: int = 1
            while index < count and valid != 0:
                original = pcc_gc_load_ptr(source, ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
                item = pcc_gc_load_ptr(target, ptr_add(target, PYTUPLEOBJECT_ITEMS_OFFSET + (index - 1) * C_POINTER_SIZE))
                if ptr_eq(original, item) == 0:
                    valid = 0
                index = index + 1
        _special_drop(slots, tokens, _BOUND_SIGNATURE_OUTPUT_VECTOR)
        _special_drop(slots, tokens, _BOUND_SIGNATURE_VECTOR)
        if valid == 0:
            _special_drop(slots, tokens, _BOUND_SIGNATURE_OUTPUT)
            return 0
        part = part + 1
    atomic_rmw_i32("or", load_ptr(slots, _BOUND_SIGNATURE_SOURCE * C_POINTER_SIZE),
        PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_TUPLE_BOUND_SIGNATURE, "relaxed")
    return 1


def _bound_signature_of_callable(slots, tokens) -> int:
    """(*args, **kwargs), for a method that is no function: a class, or an
    instance with __call__. Its own call checks the arguments."""
    store_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE, py_member_signature_new(2))
    if _special_adopt(slots, tokens, _BOUND_SIGNATURE_OUTPUT) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("bound signature allocation failed"))
    if py_member_formal(load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE),
            0, cstr("args"), 3, null()) != 0:
        return -1
    if py_member_formal(load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE),
            1, cstr("kwargs"), 4, null()) != 0:
        return -1
    if _bound_signature_finish(slots, tokens) != 0:
        return -1
    return _BOUND_SIGNATURE_VARARGS


def _bound_signature_wrap_body(slots, tokens) -> int:
    method = load_ptr(slots, _BOUND_SIGNATURE_METHOD * C_POINTER_SIZE)
    if is_tagged_int(method) != 0:
        return _bound_signature_of_callable(slots, tokens)
    if not _ptr_can_have_header(method):
        return _bound_signature_original_captures(slots, tokens)
    if load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return _bound_signature_of_callable(slots, tokens)
    if _special_copy(slots, tokens, _BOUND_SIGNATURE_FUNCTION_CAPTURES,
            ptr_add(method, 64), 0) != 0:
        return -1
    captures = load_ptr(slots, _BOUND_SIGNATURE_FUNCTION_CAPTURES * C_POINTER_SIZE)
    if not _ptr_can_have_header(captures):
        return _bound_signature_original_captures(slots, tokens)
    if load_i32(captures, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE or py_tuple_len(captures) != 2:
        return _bound_signature_original_captures(slots, tokens)
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_SOURCE,
            _BOUND_SIGNATURE_FUNCTION_CAPTURES, 1) != 0:
        return -1
    signature = load_ptr(slots, _BOUND_SIGNATURE_SOURCE * C_POINTER_SIZE)
    if not _ptr_can_have_header(signature):
        return _bound_signature_original_captures(slots, tokens)
    if load_i32(signature, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE or py_tuple_len(signature) < 5:
        return _bound_signature_original_captures(slots, tokens)
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_ITEM,
            _BOUND_SIGNATURE_SOURCE, 0) != 0:
        return -1
    valid: int = _special_name_equal(
        load_ptr(slots, _BOUND_SIGNATURE_ITEM * C_POINTER_SIZE),
        cstr("__pcc_func_signature_v1__"), 25)
    _special_drop(slots, tokens, _BOUND_SIGNATURE_ITEM)
    if valid == 0:
        return _bound_signature_original_captures(slots, tokens)

    # Validate all four vectors before copying them. Signatureless builtin
    # adapters retain their original two-capture convention; allocation or
    # ownership errors must never silently discard a compiled signature.
    count: int = -1
    part: int = 1
    while part <= 4:
        if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_VECTOR,
                _BOUND_SIGNATURE_SOURCE, part) != 0:
            return -1
        vector = load_ptr(slots, _BOUND_SIGNATURE_VECTOR * C_POINTER_SIZE)
        if not _ptr_can_have_header(vector):
            return _bound_signature_original_captures(slots, tokens)
        if load_i32(vector, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
            return _bound_signature_original_captures(slots, tokens)
        length: int = py_tuple_len(vector)
        if part == 1:
            count = length
        if length != count or count <= 0:
            return _bound_signature_original_captures(slots, tokens)
        _special_drop(slots, tokens, _BOUND_SIGNATURE_VECTOR)
        part = part + 1

    # A leading *args takes the receiver with the other positional arguments,
    # so no formal is elided: the bound signature is the function's own.
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_VECTOR,
            _BOUND_SIGNATURE_SOURCE, 2) != 0:
        return -1
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_ITEM,
            _BOUND_SIGNATURE_VECTOR, 0) != 0:
        return -1
    leading_kind: int = py_int_value_i64(load_ptr(slots, _BOUND_SIGNATURE_ITEM * C_POINTER_SIZE))
    _special_drop(slots, tokens, _BOUND_SIGNATURE_ITEM)
    _special_drop(slots, tokens, _BOUND_SIGNATURE_VECTOR)
    if leading_kind == 3:
        if _special_copy(slots, tokens, _BOUND_SIGNATURE_OUTPUT,
                ptr_add(slots, _BOUND_SIGNATURE_SOURCE * C_POINTER_SIZE), 0) != 0:
            return -1
        if _bound_signature_finish(slots, tokens) != 0:
            return -1
        return _BOUND_SIGNATURE_VARARGS

    # A compiler-owned static descriptor may already contain the exact
    # receiver-elided signature. Validate it against the live signature;
    # malformed or legacy signatures keep the original checked copy.
    if py_tuple_len(load_ptr(slots, _BOUND_SIGNATURE_SOURCE * C_POINTER_SIZE)) == 6:
        prepared: int = _bound_signature_prepared_projection(slots, tokens, count)
        if prepared < 0:
            return -1
        if prepared != 0:
            return _bound_signature_finish(slots, tokens)

    if _special_tuple_new(slots, tokens, _BOUND_SIGNATURE_OUTPUT, 5) != 0:
        return -1
    if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_ITEM,
            _BOUND_SIGNATURE_SOURCE, 0) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE),
        0, load_ptr(slots, _BOUND_SIGNATURE_ITEM * C_POINTER_SIZE))
    _special_drop(slots, tokens, _BOUND_SIGNATURE_ITEM)
    part = 1
    while part <= 4:
        if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_VECTOR,
                _BOUND_SIGNATURE_SOURCE, part) != 0:
            return -1
        if _special_tuple_new(slots, tokens, _BOUND_SIGNATURE_OUTPUT_VECTOR, count - 1) != 0:
            return -1
        index: int = 1
        while index < count:
            if _special_tuple_item(slots, tokens, _BOUND_SIGNATURE_ITEM,
                    _BOUND_SIGNATURE_VECTOR, index) != 0:
                return -1
            py_tuple_set_item(load_ptr(slots, _BOUND_SIGNATURE_OUTPUT_VECTOR * C_POINTER_SIZE),
                index - 1, load_ptr(slots, _BOUND_SIGNATURE_ITEM * C_POINTER_SIZE))
            _special_drop(slots, tokens, _BOUND_SIGNATURE_ITEM)
            if py_err_occurred() != 0:
                return -1
            index = index + 1
        py_tuple_set_item(load_ptr(slots, _BOUND_SIGNATURE_OUTPUT * C_POINTER_SIZE),
            part, load_ptr(slots, _BOUND_SIGNATURE_OUTPUT_VECTOR * C_POINTER_SIZE))
        _special_drop(slots, tokens, _BOUND_SIGNATURE_OUTPUT_VECTOR)
        _special_drop(slots, tokens, _BOUND_SIGNATURE_VECTOR)
        if py_err_occurred() != 0:
            return -1
        part = part + 1
    return _bound_signature_finish(slots, tokens)


def _wrap_bound_captures(method_slot, captures_slot, result_slot) -> int:
    """Returns 0, _BOUND_SIGNATURE_VARARGS or, with an exception, -1."""
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    varargs: int = 0
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _BOUND_SIGNATURE_METHOD, method_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, _BOUND_SIGNATURE_CAPTURES, captures_slot, 0)
        if status == 0:
            status = _bound_signature_wrap_body(slots, tokens)
        if status == _BOUND_SIGNATURE_VARARGS:
            varargs = _BOUND_SIGNATURE_VARARGS
            status = 0
        if status == 0:
            status = _special_publish(slots, tokens, result_slot)
    if status != 0:
        _special_error(cstr("bound signature copy failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return varargs if status == 0 else status


def _call_pyfunc_bound_args(func, bound_args):
    # The outer bound PyFunc already normalized varargs/keyword-only/defaults.
    # Forward its context while consuming those slots without rebinding them.
    return py_func_call_bound_forward(func, bound_args)


def _bound_clear_root(slots, offset: int) -> None:
    pcc_gc_store_root(ptr_add(slots, offset), null())


def _bound_varargs_build(slots) -> None:
    """Build the full arguments of a method whose first formal is *args.

    The bound form is normalized with the method's own signature: the first
    argument is the tuple of positional arguments, which the receiver heads.
    """
    n_args: int = py_tuple_len(load_ptr(slots, 16))
    store_ptr(slots, 56, py_tuple_get(load_ptr(slots, 16), 0))
    if ptr_is_null(load_ptr(slots, 56)):
        return
    count: int = py_tuple_len(load_ptr(slots, 56))
    store_ptr(slots, 64, py_tuple_new(count + 1))
    if ptr_is_null(load_ptr(slots, 64)):
        return
    py_tuple_set_item(load_ptr(slots, 64), 0, load_ptr(slots, 32))
    i: int = 0
    while i < count:
        store_ptr(slots, 72, py_tuple_get(load_ptr(slots, 56), i))
        if ptr_is_null(load_ptr(slots, 72)):
            return
        py_tuple_set_item(load_ptr(slots, 64), i + 1, load_ptr(slots, 72))
        _bound_clear_root(slots, 72)
        i = i + 1
    _bound_clear_root(slots, 56)
    func = load_ptr(slots, 24)
    if is_tagged_int(func) != 0 or load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        # _bound_signature_of_callable: the other argument is the keywords.
        store_ptr(slots, 56, py_tuple_get(load_ptr(slots, 16), 1))
        if ptr_is_null(load_ptr(slots, 56)):
            return
        store_ptr(slots, 0, py_obj_call(load_ptr(slots, 24), load_ptr(slots, 64), load_ptr(slots, 56)))
        return
    store_ptr(slots, 48, py_tuple_new(n_args))
    if ptr_is_null(load_ptr(slots, 48)):
        return
    py_tuple_set_item(load_ptr(slots, 48), 0, load_ptr(slots, 64))
    _bound_clear_root(slots, 64)
    i = 1
    while i < n_args:
        store_ptr(slots, 56, py_tuple_get(load_ptr(slots, 16), i))
        if ptr_is_null(load_ptr(slots, 56)):
            return
        py_tuple_set_item(load_ptr(slots, 48), i, load_ptr(slots, 56))
        _bound_clear_root(slots, 56)
        i = i + 1
    store_ptr(slots, 0, _call_pyfunc_bound_args(load_ptr(slots, 24), load_ptr(slots, 48)))


def _bound_entry_build(slots, varargs: int) -> None:
    # output0, captures8, args16, function24, self32, full48,
    # current arg56, arg1 64, arg2 72, saved error80.
    func = py_tuple_get(load_ptr(slots, 8), 0)
    store_ptr(slots, 24, func)
    if ptr_is_null(func):
        return
    # The slot is already registered. Query can park, so reload after it.
    managed: int = _ptr_can_have_header(func)
    func = load_ptr(slots, 24)
    self_obj = py_tuple_get(load_ptr(slots, 8), 1)
    store_ptr(slots, 32, self_obj)
    if ptr_is_null(self_obj):
        return
    if varargs != 0:
        _bound_varargs_build(slots)
        return
    n_args: int = py_tuple_len(load_ptr(slots, 16))
    func = load_ptr(slots, 24)
    if managed and load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        full = py_tuple_new(n_args + 1)
        store_ptr(slots, 48, full)
        if ptr_is_null(full):
            return
        py_tuple_set_item(load_ptr(slots, 48), 0, load_ptr(slots, 32))
        i: int = 0
        while i < n_args:
            arg = py_tuple_get(load_ptr(slots, 16), i)
            store_ptr(slots, 56, arg)
            if ptr_is_null(arg):
                return
            py_tuple_set_item(load_ptr(slots, 48), i + 1, load_ptr(slots, 56))
            _bound_clear_root(slots, 56)
            i = i + 1
        result = _call_pyfunc_bound_args(load_ptr(slots, 24), load_ptr(slots, 48))
        store_ptr(slots, 0, result)
    elif n_args >= 0 and n_args <= 3:
        i: int = 0
        while i < n_args:
            arg = py_tuple_get(load_ptr(slots, 16), i)
            store_ptr(slots, 56 + i * 8, arg)
            if ptr_is_null(arg):
                return
            i = i + 1
        if n_args == 0:
            result = call_ptr1(load_ptr(slots, 24), load_ptr(slots, 32))
        elif n_args == 1:
            result = call_ptr2(load_ptr(slots, 24), load_ptr(slots, 32), load_ptr(slots, 56))
        elif n_args == 2:
            result = call_ptr3(load_ptr(slots, 24), load_ptr(slots, 32), load_ptr(slots, 56), load_ptr(slots, 64))
        else:
            result = call_ptr4(load_ptr(slots, 24), load_ptr(slots, 32), load_ptr(slots, 56), load_ptr(slots, 64), load_ptr(slots, 72))
        store_ptr(slots, 0, result)


@c_abi_export("pcc_instance_bound_method_entry")
def _instance_bound_method_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _instance_bound_call(captures, args, 0)


@c_abi_export("pcc_instance_bound_varargs_entry")
def _instance_bound_varargs_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _instance_bound_call(captures, args, _BOUND_SIGNATURE_VARARGS)


@c_abi_export("pcc_instance_bound_object_entry")
def _instance_bound_object_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """Call a bound callable other than a function, such as a C extension's
    own function type: ``args`` holds the positional tuple and the keywords."""
    method = py_tuple_get(captures, 0)
    receiver = py_tuple_get(captures, 1)
    given = py_tuple_get(args, 0)
    keywords = py_tuple_get(args, 1)
    count: int = py_tuple_len(given)
    result = null()
    full = py_tuple_new(count + 1)
    if ptr_is_null(full) == 0:
        py_tuple_set_item(full, 0, receiver)
        index: int = 0
        while index < count:
            item = py_tuple_get(given, index)
            py_tuple_set_item(full, index + 1, item)
            py_decref(item)
            index = index + 1
        passed = keywords
        if py_obj_len(keywords) == 0:
            passed = global_load_ptr("py_None")
        result = py_obj_call(method, full, passed)
        py_decref(full)
    py_decref(keywords)
    py_decref(given)
    py_decref(receiver)
    py_decref(method)
    return _class_require_result(result, cstr("bound method"),
                                 cstr("class callback returned NULL without setting an exception"))


@c_abi_export("pcc_is_instance_bound_method")
def pcc_is_instance_bound_method(function: c_ptr) -> int:
    """Whether a live function object is a compiled function bound to an
    instance: its first capture is the pair of that function and the instance.
    """
    return ptr_eq(load_ptr(function, 56), function_addr("pcc_instance_bound_method_entry"))


def _is_bound_method_entry(entry: c_ptr) -> int:
    if ptr_eq(entry, function_addr("pcc_instance_bound_method_entry")) != 0:
        return 1
    if ptr_eq(entry, function_addr("pcc_instance_bound_object_entry")) != 0:
        return 1
    return ptr_eq(entry, function_addr("pcc_instance_bound_varargs_entry"))


def _object_method_captures() -> c_ptr:
    """The signature ``(*args, **kwargs)``."""
    names = py_tuple_new(2)
    kinds = py_tuple_new(2)
    has_defaults = py_tuple_new(2)
    defaults = py_tuple_new(2)
    wrapper = null()
    if ptr_is_null(names) == 0 and ptr_is_null(kinds) == 0 and ptr_is_null(has_defaults) == 0 and ptr_is_null(defaults) == 0:
        if _object_new_signature_formal(names, kinds, has_defaults, defaults, 0, cstr("args"), 3):
            if _object_new_signature_formal(names, kinds, has_defaults, defaults, 1, cstr("kwargs"), 4):
                wrapper = _signature_captures(names, kinds, has_defaults, defaults)
    py_decref(defaults)
    py_decref(has_defaults)
    py_decref(kinds)
    py_decref(names)
    return wrapper


@c_abi_export("py_instance_bind_object")
def py_instance_bind_object(method, self_obj, name):
    """NEW bound method of a callable that is any object but a function."""
    pair = py_tuple_new(2)
    if ptr_is_null(pair) != 0:
        return null()
    py_tuple_set_item(pair, 0, method)
    py_tuple_set_item(pair, 1, self_obj)
    bound = null()
    captures = _object_method_captures()
    if ptr_is_null(captures) == 0:
        py_tuple_set_item(captures, 0, pair)
        bound = py_func_new_bound(function_addr("pcc_instance_bound_object_entry"), captures, name, self_obj)
        py_decref(captures)
    py_decref(pair)
    if ptr_is_null(bound) != 0:
        return _class_require_result(null(), cstr("bound method"), cstr("bound method allocation failed"))
    atomic_rmw_i32("or", bound, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_FUNC_TRANSPARENT_CALL, "relaxed")
    return bound


def _instance_bound_call(captures: c_ptr, args: c_ptr, varargs: int) -> c_ptr:
    slots = stack_alloc(88)
    memset(slots, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_bound_callback_frame_map"), slots)
    pcc_gc_store_root(ptr_add(slots, 8), captures)
    pcc_gc_store_root(ptr_add(slots, 16), args)
    _bound_entry_build(slots, varargs)
    if ptr_is_null(load_ptr(slots, 0)):
        _class_require_result(null(), cstr("class callback"), cstr("class callback returned NULL without setting an exception"))
        error = py_current_exception()
        if ptr_is_null(error) == 0:
            py_incref(error)
            store_ptr(slots, 80, error)
    index: int = 9
    while index > 0:
        _bound_clear_root(slots, index * 8)
        index = index - 1
    error = load_ptr(slots, 80)
    if ptr_is_null(error) == 0:
        py_raise(error)
        _bound_clear_root(slots, 80)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(slots)


_BOUND_BIND_METHOD = 1
_BOUND_BIND_RECEIVER = 2
_BOUND_BIND_CAPTURES = 3
_BOUND_BIND_WRAPPED = 4
_BOUND_BIND_RESULT = 12
define_global_i32("pcc_bound_bind_borrowed_map", -2)
define_global_i32("pcc_bound_bind_result_map", 1)


def _instance_bind_method_body(slots, tokens, name) -> int:
    if _special_tuple_new(slots, tokens, _BOUND_BIND_CAPTURES, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _BOUND_BIND_CAPTURES * C_POINTER_SIZE), 0,
        load_ptr(slots, _BOUND_BIND_METHOD * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _BOUND_BIND_CAPTURES * C_POINTER_SIZE), 1,
        load_ptr(slots, _BOUND_BIND_RECEIVER * C_POINTER_SIZE))
    method = load_ptr(slots, _BOUND_BIND_METHOD * C_POINTER_SIZE)
    bound_name = name
    if _ptr_can_have_header(method) and load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        method_name = load_ptr(method, 72)
        if ptr_is_null(method_name) == 0:
            bound_name = method_name
    status: int = _wrap_bound_captures(
        ptr_add(slots, _BOUND_BIND_METHOD * C_POINTER_SIZE),
        ptr_add(slots, _BOUND_BIND_CAPTURES * C_POINTER_SIZE),
        ptr_add(slots, _BOUND_BIND_WRAPPED * C_POINTER_SIZE))
    if status < 0:
        return -1
    entry = function_addr("pcc_instance_bound_method_entry")
    if status == _BOUND_SIGNATURE_VARARGS:
        entry = function_addr("pcc_instance_bound_varargs_entry")
    if _special_adopt(slots, tokens, _BOUND_BIND_WRAPPED) != 0:
        return -1
    if py_err_occurred() != 0:
        return -1
    store_ptr(slots, _BOUND_BIND_RESULT * C_POINTER_SIZE,
        py_func_new_bound(entry,
            load_ptr(slots, _BOUND_BIND_WRAPPED * C_POINTER_SIZE), bound_name,
            load_ptr(slots, _BOUND_BIND_RECEIVER * C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, _BOUND_BIND_RESULT) != 0:
        return -1
    bound = load_ptr(slots, _BOUND_BIND_RESULT * C_POINTER_SIZE)
    if ptr_is_null(bound) != 0:
        return _special_error(cstr("bound method allocation failed"))
    atomic_rmw_i32("or", bound, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_FUNC_TRANSPARENT_CALL, "relaxed")
    return 0


def _bind_compared_signature(method, self_obj, name):
    """The NEW bound method of a function whose bound signature an earlier
    binding has compared; NULL, with nothing done, for another function, and
    with an exception where memory is out."""
    captures = load_ptr(method, 64)
    if not _ptr_can_have_header(captures) or load_i32(captures, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return null()
    if py_tuple_len(captures) != 2:
        return null()
    signature = load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE)
    if not _ptr_can_have_header(signature) or load_i32(signature, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return null()
    if (load_i32(signature, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_TUPLE_BOUND_SIGNATURE) == 0:
        return null()
    projected = load_ptr(signature, PYTUPLEOBJECT_ITEMS_OFFSET + 5 * C_POINTER_SIZE)
    bound_name = load_ptr(method, 72)
    if ptr_is_null(bound_name) != 0:
        bound_name = name
    pair = py_tuple_new(2)
    if ptr_is_null(pair) != 0:
        return null()
    py_tuple_set_item(pair, 0, method)
    py_tuple_set_item(pair, 1, self_obj)
    wrapped = py_tuple_new(2)
    if ptr_is_null(wrapped) != 0:
        py_decref(pair)
        return null()
    py_tuple_set_item(wrapped, 0, pair)
    py_tuple_set_item(wrapped, 1, projected)
    py_decref(pair)
    bound = py_func_new_bound(function_addr("pcc_instance_bound_method_entry"), wrapped, bound_name, self_obj)
    py_decref(wrapped)
    if ptr_is_null(bound) != 0:
        _special_error(cstr("bound method allocation failed"))
        return null()
    # Nothing else has the new object yet.
    store_i32(bound, PYOBJECTHEADER_FLAGS_OFFSET,
        load_i32(bound, PYOBJECTHEADER_FLAGS_OFFSET) | PY_FLAG_FUNC_TRANSPARENT_CALL)
    return bound


@c_abi_export("py_instance_bind_method")
def py_instance_bind_method(method, self_obj, name):
    if ptr_is_null(method) != 0 or ptr_is_null(self_obj) != 0:
        return null()
    # ``method`` may also be a native code address.
    if _ptr_can_have_header(method) and load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return py_instance_bind_object(method, self_obj, name)
    if _ptr_can_have_header(method) and py_err_occurred() == 0:
        bound = _bind_compared_signature(method, self_obj, name)
        if ptr_is_null(bound) == 0 or py_err_occurred() != 0:
            return bound
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, method)
    store_ptr(borrowed, C_POINTER_SIZE, self_obj)
    pcc_gc_frame_enter(global_addr("pcc_bound_bind_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_bound_bind_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _BOUND_BIND_METHOD, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, _BOUND_BIND_RECEIVER, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _instance_bind_method_body(slots, tokens, name)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("method binding failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


def _bound_method_function_slot_locked(bound):
    # The caller holds the graph transaction and an address lease on bound.
    # Only this exact wrapper owns the (method, self) capture convention.
    if not _ptr_can_have_header(bound):
        return null()
    if load_i32(bound, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    if _is_bound_method_entry(load_ptr(bound, 56)) == 0:
        return null()
    captures = pcc_gc_resolve_root_slot_unlocked(ptr_add(bound, 64), 0)
    if not _ptr_can_have_header(captures):
        return null()
    if load_i32(captures, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return null()
    if py_tuple_len(captures) != 2:
        return null()
    source = ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET)
    first = pcc_gc_resolve_root_slot_unlocked(source, 0)
    if not _ptr_can_have_header(first):
        # A native method's first capture may be an untraced code address.
        return null()
    if load_i32(first, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        # _wrap_bound_captures stores (original captures, bound signature).
        if py_tuple_len(first) != 2:
            return null()
        source = ptr_add(first, PYTUPLEOBJECT_ITEMS_OFFSET)
        first = pcc_gc_resolve_root_slot_unlocked(source, 0)
        if ptr_eq(load_ptr(bound, 56), function_addr("pcc_instance_bound_object_entry")) != 0:
            return source
        if not _ptr_can_have_header(first):
            return null()
    if load_i32(first, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    return source


@c_abi_export("pcc_class_function_binds_instance")
def _function_binds_instance(fn) -> int:
    """Whether a verified PY_TYPE_FUNC acts as a function descriptor.

    Methods already own their receiver. Builtin and extension functions
    have no function descriptor either, nor have the static functions of a
    builtin type, __new__ and maketrans. An unbound native descriptor such
    as dict.get has none of these markers and still needs its receiver.
    """
    flags: int = load_i32(fn, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_FUNC_BUILTIN) != 0:
        return 0
    if (flags & PY_FLAG_FUNC_NATIVE_MEMBER) != 0:
        name = load_ptr(fn, 72)
        if ptr_is_null(name) == 0 and (_strs_eq(name, cstr("__new__")) != 0 or _strs_eq(name, cstr("maketrans")) != 0):
            return 0
    if ptr_is_null(load_ptr(fn, 16)) == 0 or ptr_is_null(load_ptr(fn, 80)) == 0:
        return 0
    return 1


@c_abi_export("py_func_kind")
def py_func_kind(fn) -> int:
    """type(fn) for a function object: 0 function, 1 builtin function or
    method, 2 bound method; -1 for anything else.

    A user function bound to an instance runs through the instance-method
    entry. A builtin carries PY_FLAG_FUNC_BUILTIN; a runtime method bound to
    its receiver, and a C-extension function, are builtin methods too.
    """
    if ptr_is_null(fn) != 0 or is_tagged_int(fn) != 0:
        return -1
    fn = fn
    if load_i32(fn, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return -1
    if _is_bound_method_entry(load_ptr(fn, 56)) != 0:
        return 2
    if _function_binds_instance(fn) == 0:
        return 1
    return 0


@c_abi_export("py_bound_method_function")
def py_bound_method_function(bound):
    """NEW live original function, or the other object a method was made
    from; NULL for non-wrapper/native entries.

    Diagnostic callers already hold the bound object stable. Inspect existing
    owning capture slots under the graph lock; only after managed FUNC proof
    acquire the result reference. No raw code pointer becomes a root.
    """
    result_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(result_slot, 0, null())
    pcc_py_gc_minor_graph_lock()
    source = _bound_method_function_slot_locked(bound)
    if ptr_is_null(source) == 0:
        original = load_ptr(source, 0)
        py_incref(original)
        store_ptr(result_slot, 0, original)
    pcc_py_gc_minor_graph_unlock()
    return pcc_gc_take_slot(result_slot)


@c_abi_export("py_bound_method_self")
def py_bound_method_self(bound):
    """NEW receiver of an instance-method wrapper, or NULL for anything else.

    Argument errors of a native type member called through a bound method
    name the receiver's type, as CPython's bound builtin methods do.
    """
    result_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(result_slot, 0, null())
    pcc_py_gc_minor_graph_lock()
    source = _bound_method_function_slot_locked(bound)
    if ptr_is_null(source) == 0:
        # The receiver follows the method in its (method, self) pair, which
        # is the captures or, wrapped with a bound signature, their first item.
        receiver = pcc_gc_resolve_root_slot_unlocked(ptr_add(source, C_POINTER_SIZE), 0)
        if ptr_is_null(receiver) == 0:
            py_incref(receiver)
            store_ptr(result_slot, 0, receiver)
    pcc_py_gc_minor_graph_unlock()
    return pcc_gc_take_slot(result_slot)


# Instance attribute resolution cache, one table per thread.  Resolving
# `inst.name` walked the MRO for every access: every method table for
# `__getattribute__`, then every class-attribute dict with a freshly allocated
# str key, before a field or method was found -- 56% of a native Stage2
# frontend worker.  An entry records one proven outcome for (class, name).
# The shared class epoch retires every entry on class mutation, relocation or
# deallocation, and the name is copied into the entry so a hit never reads a
# caller buffer or a freed class-owned spelling.
#   +0 class  +8 epoch  +12 kind  +16 payload
#   +24 the hash of a str with this name  +32 the length of the name
#   +36 1 when a lookup has asked everything that comes before this record:
#       no builtin or exception member and no `__getattribute__`; 2 when a store
#       has asked it; 4 when a getattr with a default gave the default
#   +40 name bytes, filled with NUL
#
# A site is a place of a compiled program that names an attribute, with as many
# zero bytes of its module as a record has before the name. It keeps the head
# of the record that answered there last. One site has one name and one use, so
# its class and its epoch tell whether it answers.
define_thread_local_ptr_null("py_attr_resolution_table")
_ATTR_RES_ENTRIES = 16384
_ATTR_RES_ENTRY_SIZE = 80
_ATTR_RES_NAME_MAX = 39
_ATTR_RES_HEAD_SIZE = 40
# A place of a program has the head of a record, and then the key of a name in
# the dict of an instance. Which entry has it is above the lowest bits of the
# word that says what was asked: see _own_place_note.
_SITE_OWN_KEY = 40
_ATTR_RES_FIELD = 1
_ATTR_RES_METHOD = 2

# The class resolves `name` to nothing: no class attribute, field or method in
# the MRO, no `__getattr__`, and not a dict subclass.  Only the instance's own
# dict can still answer.  Generic AST walks probe every node for dozens of
# field names it lacks -- 28% of the lookups in a native Stage2 frontend
# worker -- and each miss walked the MRO twice with a fresh str key.
_ATTR_RES_ABSENT = 4

# A data descriptor (a property, or an object with `__set__`/`__delete__`)
# answers for (class, name); payload is the borrowed descriptor, held by the
# class dict, so it is cached only where methods are.
_ATTR_RES_DATA_DESCRIPTOR = 5

# The class answers with an attribute that is neither a function nor a data
# descriptor -- a constant, a classmethod or staticmethod, a non-data
# descriptor -- and no field has the name.  Payload is the borrowed attribute,
# held by the class dict.  As for METHOD, the instance's own dict answers
# first (CPython's order: data descriptor, instance dict, class attribute).
# Uncached, every such read walked the MRO's dicts: 9% of a native Stage2
# codegen worker, with dataclass defaults read from instance dicts.
_ATTR_RES_CLASS_ATTR = 6

# ABSENT for a module object: after its own dict, its `__getattr__` answers.
_ATTR_RES_MODULE_ABSENT = 7

# What `cls.name` gives for the class object itself: payload is the borrowed
# value that a class of the MRO holds, or its metaclass has nothing to say and
# neither has the class (ABSENT). An address inside the class object stands for
# it in the record, so its instances' records of the same name are others.
_ATTR_RES_CLASS_READ = 8
_CLASS_OBJECT_KEY = 24

# What stands for the type of None, a bool, an int, a float or a str in a
# record that says ABSENT: two words here for each of these types.
define_global_i64_array("pcc_attr_value_keys", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def _value_key(value):
    """The address that stands for the type of such a value; NULL for any
    other. Each object with one of these tags has just that type, no dict of
    its own, and a type that a program cannot change."""
    tag: int = PY_TYPE_INT if is_tagged_int(value) != 0 else load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    return ptr_add(global_addr("pcc_attr_value_keys"), tag * 16) if tag >= PY_TYPE_NONE and tag <= PY_TYPE_STR else null()


def _attr_res_slot(table, cls, name):
    # Pooled C-string names are packed byte by byte ("kind\0width\0"), so
    # every address bit of the name selects the slot: dropping its low bits
    # put a class's neighbouring names into one slot, where they evicted each
    # other on every alternating read.
    slot: int = (
        (ptr_to_int(cls) >> 4) ^ ptr_to_int(name)
    ) & (_ATTR_RES_ENTRIES - 1)
    return ptr_add(table, slot * _ATTR_RES_ENTRY_SIZE)


@c_abi_export("pcc_class_attr_res_find")
def _attr_res_find(cls, name, kind: int):
    entry = _attr_res_find_any(cls, name)
    if ptr_is_null(entry) != 0:
        return null()
    if load_i32(entry, 12) != kind:
        return null()
    return entry


def _attr_res_find_any(cls, name):
    """The live entry for (cls, name) whatever its kind: every kind of one
    (class, name) lands in the same slot, so a caller that accepts several
    kinds compares the name once."""
    table = global_load_ptr("py_attr_resolution_table")
    if ptr_is_null(table) != 0:
        return null()
    entry = _attr_res_slot(table, cls, name)
    if ptr_eq(load_ptr(entry, 0), cls) == 0:
        return null()
    if load_i32(entry, 12) == 0:
        return null()
    if load_i32(entry, 8) != _class_attr_cache_epoch():
        return null()
    # Eight bytes per test while the record's name has them, then its last
    # bytes with the terminator. A name that ends earlier differs in the word
    # where it ends.
    length: int = load_i32(entry, 32)
    offset: int = 0
    while offset <= length:
        if ((ptr_to_int(name) + offset) & 4095) > 4088:
            # The word would reach past the name into the next page.
            if _strs_eq(ptr_add(entry, 40), name) == 0:
                return null()
            return entry
        ours: i64 = i64(load_i64(entry, 40 + offset))
        theirs: i64 = i64(load_i64(name, offset))
        if length - offset < 8:
            wanted: i64 = i64(logical_shift_right_i64(-1, (7 - (length - offset)) * 8))
            if ((ours ^ theirs) & wanted) != 0:
                return null()
            return entry
        if ours != theirs:
            return null()
        offset = offset + 8
    return null()


def _attr_res_at(cls, name, site, asked: int):
    """The live record of (cls, name) that has the bits `asked`, from the site,
    or from the table, and then the site has it as well."""
    if ptr_is_null(site) == 0 and ptr_eq(load_ptr(site, 0), cls) != 0 and load_i32(site, 8) == _class_attr_cache_epoch():
        return site
    entry = _attr_res_find_any(cls, name)
    if ptr_is_null(entry) != 0 or (load_i32(entry, 36) & asked) != asked:
        return null()
    if ptr_is_null(site) == 0:
        offset: int = 0
        while offset < _ATTR_RES_HEAD_SIZE:
            store_i64(site, offset, load_i64(entry, offset))
            offset = offset + 8
    return entry


# `__getattribute__` absence, keyed by the class alone.  Every instance
# attribute read asks this first; answering it from the name-keyed table cost
# a 17-byte name compare per access.  Entry: +0 class  +8 epoch.
define_thread_local_ptr_null("py_attr_no_getattribute_table")
_NO_GETATTRIBUTE_ENTRIES = 1024


@c_abi_export("pcc_class_no_getattribute_known")
def _no_getattribute_known(cls) -> int:
    table = global_load_ptr("py_attr_no_getattribute_table")
    if ptr_is_null(table) != 0:
        return 0
    entry = ptr_add(
        table, ((ptr_to_int(cls) >> 4) & (_NO_GETATTRIBUTE_ENTRIES - 1)) * 16
    )
    if ptr_eq(load_ptr(entry, 0), cls) == 0:
        return 0
    if load_i32(entry, 8) != _class_attr_cache_epoch():
        return 0
    return 1


def _no_getattribute_store(cls, epoch: int) -> None:
    table = global_load_ptr("py_attr_no_getattribute_table")
    if ptr_is_null(table) != 0:
        table = malloc(_NO_GETATTRIBUTE_ENTRIES * 16)
        if ptr_is_null(table) != 0:
            return
        memset(table, 0, _NO_GETATTRIBUTE_ENTRIES * 16)
        global_store_ptr("py_attr_no_getattribute_table", table)
    entry = ptr_add(
        table, ((ptr_to_int(cls) >> 4) & (_NO_GETATTRIBUTE_ENTRIES - 1)) * 16
    )
    store_ptr(entry, 0, null())
    store_i32(entry, 8, epoch)
    store_ptr(entry, 0, cls)


@c_abi_export("pcc_class_attr_res_store")
def _attr_res_store(cls, name, kind: int, payload: int, epoch: int) -> None:
    # `epoch` is sampled before the lookup that proved the outcome, so a
    # concurrent class mutation during that lookup leaves the entry stale.
    length: int = strlen(name)
    if length > _ATTR_RES_NAME_MAX:
        return
    table = global_load_ptr("py_attr_resolution_table")
    if ptr_is_null(table) != 0:
        table = malloc(_ATTR_RES_ENTRIES * _ATTR_RES_ENTRY_SIZE)
        if ptr_is_null(table) != 0:
            return
        memset(table, 0, _ATTR_RES_ENTRIES * _ATTR_RES_ENTRY_SIZE)
        global_store_ptr("py_attr_resolution_table", table)
    entry = _attr_res_slot(table, cls, name)
    store_i32(entry, 12, 0)
    store_ptr(entry, 0, cls)
    store_i32(entry, 8, epoch)
    store_i64(entry, 16, payload)
    memset(ptr_add(entry, 40), 0, _ATTR_RES_NAME_MAX + 1)
    name_hash: int = -3750763034362895579  # as pcc_dict_get_name_bytes
    i: int = 0
    while i < length:
        store_i8(entry, 40 + i, load_i8(name, i))
        name_hash = (name_hash ^ (load_i8(name, i) & 255)) * 1099511628211
        i = i + 1
    if name_hash == -1:
        name_hash = -2
    store_i64(entry, 24, name_hash)
    store_i32(entry, 32, length)
    store_i32(entry, 36, 0)
    store_i32(entry, 12, kind)


def _attr_res_note_asked(cls, name, epoch: int) -> None:
    """The lookup that just ended asked for a builtin member, an exception
    member and `__getattribute__` of `cls` in `epoch` and found none, as every
    lookup of `name` does until the epoch changes."""
    if pcc_gc_counts_alone() == 0:
        return
    entry = _attr_res_find_any(cls, name)
    if ptr_is_null(entry) == 0 and load_i32(entry, 8) == epoch:
        store_i32(entry, 36, load_i32(entry, 36) | 1)


@c_abi_export("pcc_class_attr_res_note_store")
def pcc_class_attr_res_note_store(cls, name) -> None:
    """The caller found that nothing of a builtin instance answers for a store
    of `name` in an instance of `cls`. When the class has the field or a data
    descriptor, no hook and no exception member of that name, each store goes
    to the slot or to the descriptor until the epoch changes."""
    if pcc_gc_counts_alone() == 0:
        return
    entry = _attr_res_find_any(cls, name)
    if ptr_is_null(entry) != 0 or (
            load_i32(entry, 12) != _ATTR_RES_FIELD and load_i32(entry, 12) != _ATTR_RES_DATA_DESCRIPTOR):
        return
    if _class_may_hook_stores(cls) == 0 and _instance_exc_member(cls, name) == 0:
        store_i32(entry, 36, load_i32(entry, 36) | 2)


def _nothing_behind_field(entry, name) -> int:
    """Whether the record is of a field, and an instance whose field is empty
    has no attribute `name` but in its own dict: `_instance_getattr_default_body`
    asks the class, `object` and `__getattr__` after the field. `object` has
    only names that begin with two underscores."""
    cls = load_ptr(entry, 0)
    if (load_i32(entry, 12) != _ATTR_RES_FIELD or (load_i8(name, 0) == 95 and load_i8(name, 1) == 95)
            or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_CLASS_DICT_SUBCLASS | _EXCEPTION_SUBCLASS_CLASS_FLAG)) != 0
            or _class_is_module(cls) != 0 or ptr_is_null(_class_lookup_in_mro(cls, cstr("__getattr__"))) == 0
            or ptr_is_null(_class_lookup_in_mro(cls, name)) == 0):
        return 0
    value = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(value) == 0:
        py_decref(value)
        return 0
    return 1 if py_err_occurred() == 0 else 0


@c_abi_export("pcc_class_attr_res_note_missing")
def pcc_class_attr_res_note_missing(o, name) -> None:
    """A getattr with a default found nothing at all for `o.name` and gives
    the default. While the epoch lasts, so does the next one for a class
    object, for an instance whose own dict lacks the name or whose field is
    empty, and for None, a bool, an int, a float or a str."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(o) != 0:
        return
    key = _value_key(o)
    if ptr_is_null(key) == 0:
        # No lookup writes a record for these.
        _attr_res_store(key, name, _ATTR_RES_ABSENT, 0, _class_attr_cache_epoch())
        missed = _attr_res_find_any(key, name)
        if ptr_is_null(missed) == 0:
            store_i32(missed, 36, 4)
        return
    if is_tagged_int(o) != 0:
        return
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_CLASS:
        entry = _attr_res_find_any(ptr_add(o, _CLASS_OBJECT_KEY), name)
    elif tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        entry = _attr_res_find_any(load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), name)
    else:
        return
    if ptr_is_null(entry) == 0 and (load_i32(entry, 12) == _ATTR_RES_ABSENT or _nothing_behind_field(entry, name) != 0):
        store_i32(entry, 36, load_i32(entry, 36) | 4)


@c_abi_export("pcc_class_attr_res_note_class_read")
def pcc_class_attr_res_note_class_read(cls, name) -> None:
    """The caller read `cls.name`, and nothing that it asks before the class
    itself had an answer. Those questions are about the object and the name."""
    if pcc_gc_counts_alone() == 0:
        return
    entry = _attr_res_find_any(ptr_add(cls, _CLASS_OBJECT_KEY), name)
    if ptr_is_null(entry) == 0:
        store_i32(entry, 36, load_i32(entry, 36) | 1)


def _value_miss_alone(key, name, fallback):
    """`_attr_load_at` with a default for a value of the type that `key`
    stands for: the default, when a getattr with one has missed the name."""
    entry = _attr_res_at(key, name, null(), 4)
    if ptr_is_null(entry) != 0:
        return null()
    py_incref(fallback)
    return fallback


def _class_read_alone(cls, name, fallback, site):
    """`_attr_load_at` for the attribute of a class object."""
    entry = _attr_res_at(ptr_add(cls, _CLASS_OBJECT_KEY), name, site, 1 if ptr_is_null(fallback) != 0 else 0)
    if ptr_is_null(entry) != 0:
        return null()
    asked: int = load_i32(entry, 36)
    if load_i32(entry, 12) == _ATTR_RES_ABSENT:
        if (asked & 4) == 0 or ptr_is_null(fallback) != 0:
            return null()
        py_incref(fallback)
        return fallback
    value = load_ptr(entry, 16)
    if (asked & 1) == 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):
        return null()
    return value


@c_abi_export("pcc_class_attr_load_alone")
def pcc_class_attr_load_alone(inst, name, out_self, fallback):
    return _attr_load_at(inst, name, out_self, fallback, null())


@c_abi_export("pcc_class_attr_load_at")
def _attr_load_at(inst, name, out_self, fallback, site):
    """`inst.name` (a new reference) from the resolution record of its class,
    while the process has one thread; NULL when the ordinary lookup has to
    decide, and then nothing has happened. `site`: the place that asks, or
    NULL; a site has no default.

    Only a field that is bound, a name that the instance's own dict has, a
    plain value of the class, with `out_self` a plain method: it is the
    function, and `inst` goes to `out_self`. With `fallback` also the default
    of a getattr that finds nothing, for an empty field too. pcc/proof/attr_load.py.
    """
    if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or ptr_is_null(name) != 0:
        return null()
    if ptr_is_null(fallback) == 0 and ptr_is_null(_value_key(inst)) == 0:
        return _value_miss_alone(_value_key(inst), name, fallback)
    if is_tagged_int(inst) != 0:
        return null()
    tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_CLASS:
        return _class_read_alone(inst, name, fallback, site)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return null()
    cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
    entry = _attr_res_at(cls, name, site, 1)
    if ptr_is_null(entry) != 0:
        return null()
    kind: int = load_i32(entry, 12)
    if kind == _ATTR_RES_FIELD:
        field = load_ptr(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE)
        if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
            return field
        if (ptr_is_null(field) == 0 or (load_i32(entry, 36) & 4) == 0 or ptr_is_null(fallback) != 0
                or _nothing_own(inst, name, entry) == 0):
            return null()
        py_incref(fallback)
        return fallback
    if (kind != _ATTR_RES_ABSENT and kind != _ATTR_RES_MODULE_ABSENT and kind != _ATTR_RES_CLASS_ATTR
            and (kind != _ATTR_RES_METHOD or ptr_is_null(out_self) != 0)):
        return null()
    own = _instance_dict_of(inst, cls)
    if ptr_is_null(own) == 0:
        value_slot = stack_alloc(C_POINTER_SIZE)
        found: int = pcc_dict_name_value_alone(own, name, load_i32(entry, 32), load_i64(entry, 24), value_slot)
        if found > 0:
            if ptr_is_null(site) == 0:
                _own_place_note(own, name, site)
            return load_ptr(value_slot, 0)
        if found != 0:
            return null()
    if kind == _ATTR_RES_ABSENT:
        if (load_i32(entry, 36) & 4) == 0 or ptr_is_null(fallback) != 0:
            return null()
        py_incref(fallback)
        return fallback
    value = load_ptr(entry, 16)
    if kind == _ATTR_RES_CLASS_ATTR:
        # No value of these types is a descriptor.
        if is_tagged_int(value) != 0 or (
                load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) <= PY_TYPE_SET and pcc_gc_retain_alone(value) != 0):
            return value
        return null()
    if kind != _ATTR_RES_METHOD or pcc_gc_retain_alone(value) == 0:
        return null()
    store_ptr(out_self, 0, inst)
    return value


def _own_place_note(own, name, site) -> None:
    """The dict `own` of an instance has the name of the place `site`: notes the
    entry, if its key is the one str that stands for this name in the whole
    program and so outlives the dict. The word at +36 has what was asked in
    its lowest three bits, how often an entry was noted in the next three,
    and one more than its number in the rest. Objects of one class can have
    their names in different entries, so a place stops noting after a while."""
    word: int = load_i32(site, 36)
    if (word & 56) == 56:
        return
    key = pcc_cached_name_key(name)
    place: int = -1 if ptr_is_null(key) != 0 else pcc_dict_place_of_name(own, key)
    if place < 0 or place >= 33554431:
        store_i32(site, 36, (word & 7) | 56)
        return
    store_ptr(site, _SITE_OWN_KEY, key)
    store_i32(site, 36, (word & 7) | ((word & 56) + 8) | ((place + 1) << 6))


def _own_value_at_place(o, site):
    """What the entry that the place `site` noted has for its name in the dict
    of `o`, an instance of its class; NULL when it has another key or there is
    no dict. pcc/proof/dict_place.py: a lookup finds the same."""
    own = _instance_dict_of(o, load_ptr(site, 0))
    if ptr_is_null(own) != 0 or load_i32(own, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
        return null()
    return pcc_dict_value_at_place(own, load_ptr(site, _SITE_OWN_KEY), (load_i32(site, 36) >> 6) - 1)


@c_abi_export("pcc_class_has_native_entry_alone")
def pcc_class_has_native_entry_alone(obj, name, entry, site) -> int:
    """`py_obj_method_has_native_entry` while the process has one thread, or -1
    when that has to decide. pcc/proof/lone_field.py."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return -1
    tag: int = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return -1
    cls = load_ptr(obj, PYINSTANCEOBJECT_CLS_OFFSET)
    record = _attr_res_at(cls, name, site, 0)
    if ptr_is_null(record) != 0 or load_i32(record, 12) != _ATTR_RES_METHOD:
        return 0
    func = load_ptr(record, 16)
    # Offsets 56 and 80 are the native entry and a bound function's receiver.
    if ptr_eq(load_ptr(func, 56), entry) == 0 or ptr_is_null(load_ptr(func, 80)) == 0:
        return 0
    own = _instance_dict_of(obj, cls)
    if ptr_is_null(own) != 0:
        return 1
    value_slot = stack_alloc(C_POINTER_SIZE)
    # The instance's own dict answers before a class function does.
    found: int = pcc_dict_name_value_alone(own, name, load_i32(record, 32), load_i64(record, 24), value_slot)
    if found > 0:
        py_decref(load_ptr(value_slot, 0))
    return 1 if found == 0 else 0


@c_abi_export("pcc_class_attr_store_alone")
def pcc_class_attr_store_alone(inst, name, value, site) -> int:
    """`inst.name = value` from the resolution record of its class, while the
    process has one thread: 1 when a field of the instance has the value, 0
    when the ordinary store has to decide, and then nothing has happened.
    pcc/proof/lone_store.py."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0 or ptr_is_null(name) != 0:
        return 0
    tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
    entry = _attr_res_at(cls, name, site, 2)
    if (ptr_is_null(entry) != 0 or load_i32(entry, 12) != _ATTR_RES_FIELD
            or ptr_is_null(_instance_fields_dict(inst, cls)) == 0):
        return 0
    return pcc_gc_store_alone(ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE), value)


def _site_knows(o, site) -> int:
    """Whether the site has the live record for the class of the instance `o`
    and the process has one thread."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    if ptr_eq(load_ptr(site, 0), load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)) == 0:
        return 0
    return 1 if load_i32(site, 8) == _class_attr_cache_epoch() else 0


def _property_function_at(site, offset: int):
    """The getter or the setter, by its offset in a property, of the data
    descriptor that the site knows, BORROWED; NULL unless it is a property and
    that a function."""
    descriptor = load_ptr(site, 16)
    if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_PROPERTY:
        return null()
    function = load_ptr(descriptor, offset)
    if (ptr_is_null(function) != 0 or is_tagged_int(function) != 0
            or load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC):
        return null()
    return function


def _property_read_at(o, name, site):
    """``o.name`` where the site knows a data descriptor: by the getter of a
    property, when that takes its receiver and nothing else."""
    getter = _property_function_at(site, PYPROPERTYOBJECT_FGET_OFFSET)
    if ptr_is_null(getter) == 0:
        handled = stack_alloc(8)
        # The getter can drop the last name of ``o``.
        py_incref(o)
        result = pcc_func_call_one(getter, o, handled)
        if ptr_is_null(result) != 0 and load_i64(handled, 0) != 0:
            result = _descriptor_read_failed(o, load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), name, null(), null())
            if ptr_is_null(result) != 0:
                pcc_attribute_error_context(o, name)
        py_decref(o)
        if load_i64(handled, 0) != 0:
            return result
    return pcc_obj_getattr_by_record(o, name, site)


def _property_store_at(o, name, value, site) -> int:
    """``o.name = value`` where the site knows a data descriptor, as in
    _property_read_at."""
    setter = _property_function_at(site, PYPROPERTYOBJECT_FSET_OFFSET)
    if ptr_is_null(setter) == 0:
        handled = stack_alloc(8)
        py_incref(o)
        py_incref(value)
        result = pcc_func_call_two(setter, o, value, handled)
        py_decref(value)
        py_decref(o)
        if load_i64(handled, 0) != 0:
            if ptr_is_null(result) != 0:
                return -1
            py_decref(result)
            return 0
    return pcc_obj_setattr_by_record(o, name, value, site)


@c_abi_export("py_obj_getattr_at")
def py_obj_getattr_at(o, name, site):
    """py_obj_getattr where a compiled program names the attribute. A field of
    the class that the site knows, and a name of the instance's own dict in the
    entry that it noted, take no lookup, and neither does a property of the
    class. pcc/proof/attr_site.py."""
    if _site_knows(o, site) != 0:
        kind: int = load_i32(site, 12)
        if kind == _ATTR_RES_FIELD:
            field = load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE)
            if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
                return field
        elif kind == _ATTR_RES_DATA_DESCRIPTOR:
            return _property_read_at(o, name, site)
        elif load_i32(site, 36) >= 64:
            value = _own_value_at_place(o, site)
            if ptr_is_null(value) == 0:
                return value
    return pcc_obj_getattr_by_record(o, name, site)


def _nothing_own(o, name, site) -> int:
    """Whether `o`, an instance of the class that the site knows, has no dict
    of its own or finds nothing of this name in it. The record has the hash
    and the length of the name."""
    own = _instance_dict_of(o, load_ptr(site, 0))
    if ptr_is_null(own) != 0:
        return 1
    return pcc_dict_lacks_name(own, name, load_i32(site, 32), load_i64(site, 24))


def _wrapped_function_at(site, wrapper: int, offset: int):
    """The function in the classmethod or staticmethod, by its type and the
    function's offset in it, that the site knows, BORROWED; NULL when the
    class attribute there is another object, or wraps one. ``__init__`` can
    give a wrapper another function, so the site does not keep that."""
    value = load_ptr(site, 16)
    if is_tagged_int(value) != 0 or load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) != wrapper:
        return null()
    function = load_ptr(value, offset)
    if (ptr_is_null(function) != 0 or is_tagged_int(function) != 0
            or load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC):
        return null()
    return function


@c_abi_export("pcc_class_method_alone")
def pcc_class_method_alone(o, name, site):
    """The method ``o.name`` that py_obj_load_method_at finds at the site,
    BORROWED from it; NULL where that has to look further."""
    if (_site_knows(o, site) != 0 and load_i32(site, 12) == _ATTR_RES_METHOD
            and _nothing_own(o, name, site) != 0):
        return load_ptr(site, 16)
    return null()


@c_abi_export("pcc_class_wrapped_method_alone")
def pcc_class_wrapped_method_alone(o, name, site, receiver_out):
    """pcc_class_method_alone for the function in a classmethod, with the class
    of ``o`` in ``receiver_out``, or in a staticmethod, with NULL there."""
    if (_site_knows(o, site) == 0 or load_i32(site, 12) != _ATTR_RES_CLASS_ATTR
            or _nothing_own(o, name, site) == 0):
        return null()
    function = _wrapped_function_at(site, PY_TYPE_CLASSMETHOD, PYCLASSMETHODOBJECT_FUNC_OFFSET)
    if ptr_is_null(function) == 0:
        store_ptr(receiver_out, 0, load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET))
        return function
    store_ptr(receiver_out, 0, null())
    return _wrapped_function_at(site, PY_TYPE_STATICMETHOD, PYSTATICMETHODOBJECT_FUNC_OFFSET)


@c_abi_export("py_obj_load_method_at")
def py_obj_load_method_at(o, name, out_self, site):
    """py_obj_load_method at a site: a method of a class whose instance has
    nothing of that name in a dict of its own, or what that dict has."""
    if _site_knows(o, site) != 0:
        if load_i32(site, 12) == _ATTR_RES_METHOD and _nothing_own(o, name, site) != 0:
            method = load_ptr(site, 16)
            if pcc_gc_retain_alone(method) != 0:
                store_ptr(out_self, 0, o)
                return method
        elif load_i32(site, 36) >= 64:
            value = _own_value_at_place(o, site)
            if ptr_is_null(value) == 0:
                # The caller reuses this slot in a loop. An instance's
                # own callable takes no implicit receiver, even after a
                # class method at the same site.
                store_ptr(out_self, 0, null())
                return value
        elif load_i32(site, 12) == _ATTR_RES_CLASS_ATTR:
            receiver = stack_alloc(C_POINTER_SIZE)
            function = pcc_class_wrapped_method_alone(o, name, site, receiver)
            if ptr_is_null(function) == 0:
                # ``out_self`` can only say that ``o`` comes first.
                store_ptr(out_self, 0, null())
                if ptr_is_null(load_ptr(receiver, 0)) == 0:
                    return _classmethod_bind(load_ptr(site, 16), load_ptr(receiver, 0))
                py_incref(function)
                return function
    return pcc_obj_load_method_by_record(o, name, out_self, site)


@c_abi_export("py_load_method_roots")
def py_load_method_roots(receiver_slot, name, first_out, class_root, site):
    """py_obj_load_method_at for a call with its operands in roots.
    ``first_out`` gets the root of what the call has before its arguments:
    ``receiver_slot``; ``class_root``, empty until then, which owns the class
    for the function in a classmethod; or NULL. pcc/proof/method_roots.py."""
    o = load_ptr(receiver_slot, 0)
    method = pcc_class_method_alone(o, name, site)
    if ptr_is_null(method) == 0 and pcc_gc_retain_alone(method) != 0:
        store_ptr(first_out, 0, receiver_slot)
        return method
    function = pcc_class_wrapped_method_alone(o, name, site, first_out)
    if ptr_is_null(function) == 0:
        cls = load_ptr(first_out, 0)
        if ptr_is_null(cls) == 0:
            pcc_gc_store_root(class_root, cls)
            store_ptr(first_out, 0, class_root)
        py_incref(function)
        return function
    found = py_obj_load_method_at(o, name, first_out, site)
    if ptr_is_null(load_ptr(first_out, 0)) == 0:
        store_ptr(first_out, 0, receiver_slot)
    return found


@c_abi_export("py_obj_method_has_native_entry_at")
def py_obj_method_has_native_entry_at(o, name, entry, site) -> int:
    """py_obj_method_has_native_entry at a site, as py_obj_load_method_at."""
    if _site_knows(o, site) != 0 and load_i32(site, 12) == _ATTR_RES_METHOD:
        method = load_ptr(site, 16)
        if (ptr_eq(load_ptr(method, 56), entry) != 0 and ptr_is_null(load_ptr(method, 80)) != 0
                and _nothing_own(o, name, site) != 0):
            return 1
    return pcc_obj_method_has_native_entry_by_record(o, name, entry, site)


@c_abi_export("py_obj_setattr_at")
def py_obj_setattr_at(o, name, value, site) -> int:
    """py_obj_setattr at a site: a field of an instance with no dict of its
    own, or a property of the class."""
    if _site_knows(o, site) != 0:
        # Only a store puts a record here, and it takes those of fields and of
        # data descriptors.
        if load_i32(site, 12) != _ATTR_RES_FIELD:
            return _property_store_at(o, name, value, site)
        if (ptr_is_null(_instance_dict_of(o, load_ptr(site, 0))) != 0
                and pcc_gc_store_alone(
                    ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE), value) != 0):
            return 0
    return pcc_obj_setattr_by_record(o, name, value, site)


def _field_store_alone(inst, idx: int, value, name) -> int:
    """py_instance_assign_field for a field that no hook and no descriptor
    answers for, as pcc_class_attr_store_alone."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0 or idx < 0:
        return 0
    tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):
        return 0
    if ptr_is_null(name) == 0 and ptr_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0:
        return 0
    seen: int = load_i32(global_addr("pcc_class_store_hooks"), 0)
    # _STORES_MAY_HOOK | _FIELD_MAY_BE_DESCRIPTOR in _class_store_flags(cls)
    if seen != 0 and ((load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) | (seen >> 8)) & 5) != 0:
        return 0
    if ptr_is_null(_instance_fields_dict(inst, cls)) == 0:
        return 0
    return pcc_gc_store_alone(ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE), value)


@c_abi_export("pcc_class_attr_res_hold")
def _attr_res_hold(entry):
    """A new reference to the class attribute a cached record names at +16,
    or NULL when a class write has retired the record since it was found.

    The record borrows the attribute from the class namespace, and another
    carrier may replace it there at any moment. The epoch at +8 is checked
    and the reference taken in one transaction; a writer advances the epoch,
    waits for the transactions under way (_class_attr_drop_displaced) and
    only then releases what it displaced. Each carrier has its own records,
    so carriers rarely meet on a stripe. While the process has one thread
    nothing runs between the check and the count, and neither needs a lock.
    """
    payload = load_ptr(entry, 16)
    if (
        is_tagged_int(payload) != 0
        or ptr_eq(payload, global_addr("py_none_storage")) != 0
        or ptr_eq(payload, global_addr("py_true_storage")) != 0
        or ptr_eq(payload, global_addr("py_false_storage")) != 0
    ):
        return payload
    if ptr_is_null(payload) == 0 and load_i32(entry, 8) == _class_attr_cache_epoch() and pcc_gc_retain_alone(payload) != 0:
        return payload
    held = null()
    if _fields_lock_themselves() != 0:
        plan = stack_alloc(56)
        pcc_container_lock(entry)
        if load_i32(entry, 8) != _class_attr_cache_epoch():
            pcc_container_unlock(entry)
            return null()
        held = pcc_gc_retain_plan_prepare_locked(plan, payload)
        pcc_container_unlock(entry)
        pcc_gc_retain_plan_finish(plan)
        return held
    pcc_py_gc_minor_graph_lock()
    if load_i32(entry, 8) == _class_attr_cache_epoch():
        py_incref(payload)
        held = payload
    pcc_py_gc_minor_graph_unlock()
    return held


@c_abi_export("pcc_class_attr_exchange")
def _class_attr_exchange(cls, name, value, displaced_out, follow: int) -> int:
    """Bind ``name`` in ``cls``'s own namespace, or delete it for a NULL
    ``value``, and hand the displaced attribute to the caller. With
    ``follow`` an entry of the method table follows in the same transaction:
    no reader of the table then finds the displaced attribute in it. The
    answer is 0, 1 when ``value`` still needs an entry there
    (_class_method_alias_sync), or -1 with nothing bound.

    Cached outcomes and the method table borrow class attributes, so the
    displaced one must outlive them: the caller releases it with
    _class_attr_drop_displaced once the method table follows. Writers of one
    namespace exclude each other, else both would hold the same old value and
    neither the one that the second of them displaces.
    """
    store_ptr(displaced_out, 0, null())
    create: int = 1
    if ptr_is_null(value) != 0:
        create = 0
    attrs = py_class_attrs_dict(cls, create)
    if ptr_is_null(attrs) != 0:
        return -1
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return -1
    if create != 0:
        _note_class_store_hook(cls, name, 1 if _descriptor_is_data(value) else 0)
    status: int = 0
    pcc_py_gc_minor_graph_lock()
    displaced = py_dict_get(attrs, key)
    if create != 0:
        py_dict_set(attrs, key, value)
    else:
        status = py_dict_del(attrs, key)
    if follow != 0 and status == 0:
        status = _class_method_alias_follow_locked(cls, name, value)
    _bump_class_attr_cache_epoch()
    pcc_py_gc_minor_graph_unlock()
    py_decref(key)
    store_ptr(displaced_out, 0, displaced)
    return status


@c_abi_export("pcc_class_attr_drop_displaced")
def _class_attr_drop_displaced(displaced) -> None:
    """Release a displaced class attribute after the last cached reader that
    may still be taking its own reference (_attr_res_hold)."""
    if ptr_is_null(displaced) != 0 or is_tagged_int(displaced) != 0:
        return
    if _fields_lock_themselves() != 0:
        # With one registered thread there is no other reader.
        if atomic_rmw_i64("add", global_addr("pcc_live_thread_count_py"), 0, 0, "seq_cst") > 1:
            pcc_container_lock_drain()
    py_decref(displaced)


def _attr_res_store_dict_only(cls, name, epoch: int) -> None:
    """Record ABSENT for a name that only an instance dict answered.

    Module objects and other dict-backed instances otherwise repeated the
    whole class lookup on every read of such a name. The outcome must hold
    for any instance of ``cls``: an instance without the key must still get
    nothing from the class, so no method, ``__getattr__`` or dict-subclass
    fallback may exist. The class epoch retires the entry when that changes.
    """
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        return
    if ptr_is_null(_class_lookup_in_mro(cls, name)) == 0:
        return
    if ptr_is_null(_class_lookup_in_mro(cls, cstr("__getattr__"))) == 0:
        return
    if py_err_occurred() != 0:
        return
    # object's namespace answers an instance whose dict lacks the name.
    if _object_member_name(name) != 0:
        return
    _attr_res_store(cls, name, _ATTR_RES_MODULE_ABSENT if _class_is_module(cls) != 0 else _ATTR_RES_ABSENT, 0, epoch)


def _attr_res_store_class_outcome(cls, name, class_attr, epoch: int) -> None:
    """Record what the class answers for ``name`` after an instance's own
    dict: METHOD for a binding function, CLASS_ATTR for any other attribute that is
    not a data descriptor (the caller checked that, and that no field has
    the name)."""
    kind: int = _ATTR_RES_CLASS_ATTR
    if is_tagged_int(class_attr) == 0:
        if (load_i32(class_attr, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC
                and _function_binds_instance(class_attr) != 0):
            kind = _ATTR_RES_METHOD
    _attr_res_store(cls, name, kind, ptr_to_int(class_attr), epoch)


def _attr_res_method_cacheable() -> int:
    # Methods are cached by address.
    return 1


# Class-only semantic flag. This bit has a distinct meaning on function
# objects; it is outside all collector bits and is read only after a class check.
_STRUCTSEQ_CLASS_FLAG = 8388608


@c_abi_export("pcc_class_is_structseq")
def _class_is_structseq(cls) -> bool:
    return _ptr_is_class(cls) and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _STRUCTSEQ_CLASS_FLAG) != 0


@c_abi_export("pcc_class_instance_reserved_owner_slot")
def _instance_reserved_owner_slot(inst, cls):
    # Every native instance physically reserves this owning slot, including
    # slots-only dict/exception subclasses. Public __dict__ visibility is a
    # separate policy; GC, teardown and physical copies must not use it.
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    return ptr_add(
        inst, PYINSTANCEOBJECT_FIELDS_OFFSET + n_fields * C_POINTER_SIZE
    )


def _instance_storage_slot_count(cls) -> int:
    # Declared fields, the established dynamic/builtin backing owner, then
    # any appended builtin payload owners. Existing field offsets never move.
    minimum: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) + 1
    if minimum < 1:
        minimum = 1
    count: int = (load_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET) - PYINSTANCEOBJECT_FIELDS_OFFSET) // C_POINTER_SIZE
    if count < minimum:
        count = minimum
    return count


@c_abi_export("py_class_is_str_subclass")
def py_class_is_str_subclass(cls) -> int:
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if py_builtin_type_class_tag(owner) == PY_TYPE_STR:
            return 1
        index = index + 1
    return 0


@c_abi_export("py_class_is_tuple_subclass")
def py_class_is_tuple_subclass(cls) -> int:
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if py_builtin_type_class_tag(owner) == PY_TYPE_TUPLE:
            return 1
        index = index + 1
    return 0


@c_abi_export("py_class_is_bytes_subclass")
def py_class_is_bytes_subclass(cls) -> int:
    if not _ptr_is_class(cls):
        return 0
    base = global_load_ptr("pcc_type_cls_bytes")
    if ptr_is_null(base) != 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(owner, base) != 0:
            return 1
        index = index + 1
    return 0


_FUNC_VECTOR_DESCRIPTOR_OFFSET = 48


@c_abi_export("py_class_takes_no_arguments")
def py_class_takes_no_arguments(cls) -> int:
    """1 when calling ``cls`` reaches object's own constructor: its MRO holds
    only the program's classes and object, and none defines ``__new__`` or
    ``__init__``. CPython's object.__new__ then refuses arguments."""
    if not _ptr_is_class(cls):
        return 0
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & (_EXCEPTION_SUBCLASS_CLASS_FLAG | PY_FLAG_CLASS_DICT_SUBCLASS
                 | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return 0
    init = _class_lookup_in_mro(cls, cstr("__init__"))
    if (ptr_is_null(init) == 0 and is_tagged_int(init) == 0
            and (load_i32(init, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC
                 or ptr_is_null(load_ptr(init, _FUNC_VECTOR_DESCRIPTOR_OFFSET)) == 0)):
        # The usual class: one method-table probe answers for it. A compiled
        # method has a vector descriptor; object's own, which
        # ``C.__init__ = object.__init__`` stores, has none.
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        tag: int = py_builtin_type_class_tag(owner)
        if tag != -1 and tag != -2:
            return 0
        index = index + 1
    if _object_overrides(cls, cstr("__new__")) != 0:
        return 0
    return 1 if _object_overrides(cls, cstr("__init__")) == 0 else 0


@c_abi_export("py_class_number_base")
def py_class_number_base(cls) -> int:
    """The int, float or complex payload owner in the MRO, or zero."""
    if not _ptr_is_class(cls):
        return 0
    # Resolve the owners once per query, including int as bool's base.
    integer = global_load_ptr("pcc_type_cls_int")
    floating = global_load_ptr("pcc_type_cls_float")
    imaginary = global_load_ptr("pcc_type_cls_complex")
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            if ptr_eq(owner, integer) != 0:
                return PY_TYPE_INT
            if ptr_eq(owner, floating) != 0:
                return PY_TYPE_FLOAT
            if ptr_eq(owner, imaginary) != 0:
                return PY_TYPE_COMPLEX
        index = index + 1
    return 0


# A class's storage shape cannot grow after an instance has been allocated
# or an existing instance has adopted the class. This private bit is in the
# store-hooks word, outside inherited hooks, pattern/weakref roles and check
# kind bits. Size writes and the first seal share the graph lock; all later
# instances take only the acquire-read fast path.
_CLASS_LAYOUT_SEALED = 16384


def _class_seal_layout(cls) -> None:
    if (atomic_load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "acquire") & _CLASS_LAYOUT_SEALED) == 0:
        pcc_py_gc_minor_graph_lock()
        atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _CLASS_LAYOUT_SEALED, "release")
        pcc_py_gc_minor_graph_unlock()


@c_abi_export("pcc_class_reserve_payload")
def _class_reserve_payload(cls) -> int:
    """Return 1 when the payload fits, 0 if the shape cannot grow."""
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    needed: int = PYINSTANCEOBJECT_SIZE + (n_fields + 2) * C_POINTER_SIZE
    if needed > 0x7FFFFFFF:
        return 0
    pcc_py_gc_minor_graph_lock()
    allowed: int = 1
    if _instance_storage_slot_count(cls) < n_fields + 2:
        if (atomic_load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "acquire") & _CLASS_LAYOUT_SEALED) != 0:
            allowed = 0
        else:
            store_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, needed)
    pcc_py_gc_minor_graph_unlock()
    return allowed


@c_abi_export("pcc_class_has_exception_base")
def _class_has_exception_base(cls) -> int:
    """1 if ``cls``'s MRO holds BaseException. Its instances keep their
    BaseException state (args aside: cause, context, the suppress flag and
    the traceback records) in a native exception object held in the
    appended payload owner, as CPython keeps it in the PyBaseExceptionObject
    layout, so an exception base conflicts with any of those builtins.
    While BaseException itself is being built no class derives from
    it yet, so the lookup never builds it."""
    base = py_exc_builtin_class_if_made(0)  # PY_EXC_BASE
    if ptr_is_null(base) != 0 or not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), base) != 0:
            return 1
        index = index + 1
    return 0


def _instance_exc_member(cls, name) -> int:
    """1 when ``name`` is one of BaseException's args, __cause__,
    __context__, __suppress_context__ and __traceback__, or a member of the
    builtin exception with members of its own that ``cls`` derives from
    (py_exc_has_member), ``cls`` derives from BaseException and
    none of its classes defines ``name``: the member then reads and writes
    the instance's exception state, as CPython's getset and member
    descriptors do, ahead of the instance dict."""
    if load_i8(name, 0) == 97:  # 'a'
        if _strs_eq(name, cstr("args")) == 0:
            return 0
    elif load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _EXCEPTION_SUBCLASS_CLASS_FLAG) == 0:
            return 0
        if py_exc_has_member(cls, name) == 0:
            return 0
    elif (_strs_eq(name, cstr("__cause__")) == 0 and _strs_eq(name, cstr("__context__")) == 0
            and _strs_eq(name, cstr("__suppress_context__")) == 0
            and _strs_eq(name, cstr("__traceback__")) == 0):
        return 0
    if _class_has_exception_base(cls) == 0:
        return 0
    if ptr_is_null(_class_lookup_in_mro(cls, name)) == 0:
        return 0
    attribute = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(attribute) == 0:
        py_decref(attribute)
        return 0
    return 1


@c_abi_export("pcc_class_instance_builtin_payload_slot")
def _instance_builtin_payload_slot(inst, cls):
    # The builtin payload follows the pre-existing reserved owner.
    count: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) + 1
    if count < 1:
        count = 1
    if _instance_storage_slot_count(cls) <= count:
        return null()
    return ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + count * C_POINTER_SIZE)


@c_abi_export("py_str_payload")
def py_str_payload(value):
    # Borrowed native string storage. The receiver keeps its own class,
    # identity, fields, dictionary and finalizer throughout this view.
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return null()
    value = value
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return value
    if _is_c_object(value) != 0:
        return pcc_capi_held_value(value, PY_TYPE_STR)
    if not _ptr_is_instance(value):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    # Immutable builtin payloads share an appended owner slot. Read its
    # scalar layout immediately; do not hold a borrowed class pointer over
    # another allocating lookup. Return is an immediate borrowed check only.
    count: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) + 1
    if count < 1:
        count = 1
    offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + count * C_POINTER_SIZE
    if load_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET) <= offset:
        return null()
    payload = pcc_gc_load_ptr(value, ptr_add(value, offset))
    if ptr_is_null(payload) != 0 or is_tagged_int(payload) != 0:
        return null()
    if load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return null()
    return payload


@c_abi_export("py_complex_payload")
def py_complex_payload(value):
    """Borrow the exact complex value. Keep real-only conversions separate."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return null()
    if _ptr_is_instance(value):
        cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
        slot = _instance_builtin_payload_slot(value, cls)
        if ptr_is_null(slot) != 0:
            return null()
        value = pcc_gc_load_ptr(value, slot)
        if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
            return null()
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_COMPLEX:
        return value
    return null()


@c_abi_export("py_number_payload")
def py_number_payload(value):
    """The exact int, bool or float ``value`` stands for, borrowed: the value
    itself, or the one an int or float subclass instance holds; NULL for
    anything else. Immediate view only, as py_str_payload."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return value
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL or tag == PY_TYPE_FLOAT:
        return value
    if not _ptr_is_instance(value):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    slot = _instance_builtin_payload_slot(value, cls)
    if ptr_is_null(slot) != 0:
        return null()
    payload = pcc_gc_load_ptr(value, slot)
    if ptr_is_null(payload) != 0 or is_tagged_int(payload) != 0:
        return payload
    tag = load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT:
        return payload
    return null()


@c_abi_export("py_tuple_payload")
def py_tuple_payload(value):
    # Immediate borrowed view only. A consumer that can park must acquire
    # its own payload-slot owner/lease rather than retaining this raw view.
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return null()
    value = value
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        return value
    if not _ptr_is_instance(value):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    slot = _instance_builtin_payload_slot(value, cls)
    if ptr_is_null(slot) != 0:
        return null()
    payload = pcc_gc_load_ptr(value, slot)
    if ptr_is_null(payload) != 0 or is_tagged_int(payload) != 0:
        return null()
    if load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return null()
    return payload


@c_abi_export("py_bytes_payload")
def py_bytes_payload(value):
    """The exact bytes a bytes subclass instance holds, borrowed; NULL for
    anything else, an exact bytes included. Immediate view only, as
    py_tuple_payload: the payload is immutable and lives as long as the
    instance holds it."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return null()
    if _is_c_object(value) != 0:
        return pcc_capi_held_value(value, PY_TYPE_BYTES)
    if not _ptr_is_instance(value):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    slot = _instance_builtin_payload_slot(value, cls)
    if ptr_is_null(slot) != 0:
        return null()
    payload = pcc_gc_load_ptr(value, slot)
    if ptr_is_null(payload) != 0 or is_tagged_int(payload) != 0:
        return null()
    if load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_BYTES:
        return null()
    return payload


@c_abi_export("py_bytearray_payload")
def py_bytearray_payload(value):
    """The stable bytearray object of a subclass, borrowed. Its data can move."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0 or _is_c_object(value) != 0 or not _ptr_is_instance(value):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    slot = _instance_builtin_payload_slot(value, cls)
    if ptr_is_null(slot) == 0:
        payload = pcc_gc_load_ptr(value, slot)
        if (ptr_is_null(payload) == 0 and is_tagged_int(payload) == 0
                and load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BYTEARRAY):
            return payload
    return null()


@c_abi_export("py_tuple_check")
def py_tuple_check(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    value = value
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        return 1
    if not _ptr_is_instance(value):
        return 0
    return py_class_is_tuple_subclass(
        pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    )


@c_abi_export("py_instance_copy_builtin_payload")
def py_instance_copy_builtin_payload(source, destination) -> None:
    """Give a copy the immutable value a str, tuple, int, float, complex or bytes
    subclass instance holds. The items of a dict, list or set subclass are
    copied one by one (py_pickle_copy_runtime)."""
    if not _ptr_is_instance(source) or not _ptr_is_instance(destination):
        return
    if (load_i32(load_ptr(source, PYINSTANCEOBJECT_CLS_OFFSET), PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_CLASS_DICT_SUBCLASS | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS)) != 0:
        return
    storage = py_bytearray_payload(source)
    if ptr_is_null(storage) == 0:
        # An instance copy must never share mutable bytearray storage.
        fresh = py_bytearray_from_obj(storage)
        if ptr_is_null(fresh) == 0:
            cls = load_ptr(destination, PYINSTANCEOBJECT_CLS_OFFSET)
            pcc_gc_store_field_ptr(destination, _instance_builtin_payload_slot(destination, cls), fresh)
            py_decref(fresh)
        return
    if _class_has_exception_base(load_ptr(source, PYINSTANCEOBJECT_CLS_OFFSET)) != 0:
        # An exception's payload is its mutable BaseException state, which
        # a copy never shares: CPython copies one through (cls, args, dict),
        # so the copy has the same args and no cause, context or traceback.
        roots = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(roots, 0, source)
        store_ptr(roots, C_POINTER_SIZE, destination)
        pcc_gc_frame_enter(global_addr("pcc_bound_bind_borrowed_map"), roots)
        args = py_exc_state_attr(load_ptr(roots, 0), cstr("args"))
        if ptr_is_null(args) == 0:
            py_exc_state_setattr(load_ptr(roots, C_POINTER_SIZE), cstr("args"), args)
            py_decref(args)
        pcc_gc_frame_leave(roots)
        return
    if _fields_lock_themselves() != 0:
        # Both instances' fields are under their own locks (GC0 moves
        # neither); the displaced destination value is released after them.
        cls = load_ptr(source, PYINSTANCEOBJECT_CLS_OFFSET)
        source_slot = _instance_builtin_payload_slot(source, cls)
        if ptr_is_null(source_slot) != 0:
            return
        plan = stack_alloc(128)
        pcc_gc_store_ptr_plan_init(plan, destination, _gc_backend_selected_fast())
        pcc_container_lock_pair(source, destination)
        pcc_gc_store_ptr_plan_commit_locked(
            plan, destination, _instance_builtin_payload_slot(destination, cls),
            load_ptr(source_slot, 0),
        )
        pcc_container_unlock_pair(source, destination)
        pcc_gc_store_ptr_plan_finish(plan)
        return
    pcc_py_gc_minor_graph_lock()
    source = source
    destination = destination
    cls = pcc_gc_load_ptr(source, ptr_add(source, PYINSTANCEOBJECT_CLS_OFFSET))
    source_slot = _instance_builtin_payload_slot(source, cls)
    if ptr_is_null(source_slot) == 0:
        value = pcc_gc_load_ptr(source, source_slot)
        pcc_gc_store_ptr(destination, _instance_builtin_payload_slot(destination, cls), value)
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("pcc_class_dynamic_attr_slot")
def _dynamic_attr_slot(inst):
    if not _ptr_is_instance(inst):
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
        return null()
    return _instance_reserved_owner_slot(inst, cls)


def _instance_dynamic_dict(inst, create: int):
    """The instance's attribute dict (borrowed), or NULL.

    With ``create`` a missing dict is made and stored only if the slot is
    still empty; a dict another mutator stored first is used instead. Two
    threads that each stored their own dict lost the other's attributes,
    and the dict they replaced was freed under the thread still inserting
    into it. The slot is otherwise written only for a private instance
    (construction, copy) and at deallocation, so a dict read from it stays
    valid while the caller holds the instance.
    """
    dyn_slot = _dynamic_attr_slot(inst)
    if ptr_is_null(dyn_slot) != 0:
        return null()
    dyn = pcc_gc_load_ptr(inst, dyn_slot)
    if ptr_is_null(dyn) == 0 or create == 0:
        return dyn
    fresh = py_dict_new()
    if ptr_is_null(fresh) != 0:
        return null()
    # The allocation can move the instance on a relocating collector; the
    # interior slot address is derived again from the reloaded instance.
    dyn_slot = _dynamic_attr_slot(inst)
    pcc_gc_store_field_ptr_if_empty(inst, dyn_slot, fresh)
    # The field retained ``fresh`` if it stored it; a losing dict dies here.
    py_decref(fresh)
    return pcc_gc_load_ptr(inst, dyn_slot)


# Bit 22 of a dict's header flags marks an instance dict that holds the
# instance's field-named attributes. Reading `obj.__dict__` (or vars(obj))
# moves the bound fixed fields into the instance dict, as CPython 3.11+
# materializes inline values, so writes through the dict and through
# attribute syntax see one store. While the dict is marked every field slot
# of its instance stays empty: field reads find the slot empty and take the
# value from the dict, and field writes and deletions go to the dict. A dict
# without the mark never holds a field-named key. Bit 21 is the dict's
# class-namespace flag (py_dict.py); dicts use no other type bit.
_DICT_INSTANCE_FIELDS_FLAG = 4194304


def _instance_fields_dict(inst, cls):
    """The marked dict holding the fields of `inst`, an instance of `cls`
    (borrowed), or NULL while the field slots hold them."""
    dyn = _instance_dict_of(inst, cls)
    if ptr_is_null(dyn) != 0:
        return null()
    if (load_i32(dyn, PYOBJECTHEADER_FLAGS_OFFSET) & _DICT_INSTANCE_FIELDS_FLAG) == 0:
        return null()
    return dyn


@c_abi_export("pcc_class_slots_declare")
def _slots_declare(cls, field) -> int:
    """Whether ``cls.__slots__``, its own, names ``field``."""
    declared = _class_attr_lookup_in_mro(cls, cstr("__slots__"))
    if ptr_is_null(declared) != 0:
        return 0
    if _member_tag(declared) == PY_TYPE_STR:
        same: int = _strs_eq(py_str_utf8(declared), field)
        py_decref(declared)
        return same
    names = py_tuple_from_splat(declared)
    py_decref(declared)
    if ptr_is_null(names) != 0:
        return 0
    found: int = 0
    index: int = 0
    while found == 0 and index < py_tuple_len(names):
        slot = py_tuple_get(names, index)
        if _member_tag(slot) == PY_TYPE_STR:
            mangled = _class_slot_field(load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), py_str_utf8(slot))
            if ptr_is_null(mangled) == 0:
                found = _strs_eq(mangled, field)
                free(mangled)
        py_decref(slot)
        index = index + 1
    py_decref(names)
    return found


def _field_is_base_slot(cls, idx: int) -> int:
    """1 when the ``__slots__`` of ``cls`` or a base lays out field ``idx`` of
    ``cls``, whose own instances have a ``__dict__``: the slot keeps the
    value, and the dict never shows it. Asked only once an instance's fields
    moved to its dict, or are about to."""
    name = load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE)
    if _class_own_member(cls, cstr("__slots__")) != 0 and _slots_declare(cls, name) != 0:
        return 1
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 1
    while index < count:
        base = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if (load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) != 0:
            names = load_ptr(base, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
            position: int = 0
            while position < load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET):
                if _strs_eq(load_ptr(names, position * C_POINTER_SIZE), name) != 0:
                    return 1
                position = position + 1
        index = index + 1
    return 0


@c_abi_export("pcc_class_field_name_key")
def _field_name_key(cls, idx: int):
    """A new reference to the str naming field `idx` of `cls`, or NULL."""
    names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    if ptr_is_null(names) != 0:
        return null()
    name = load_ptr(names, idx * C_POINTER_SIZE)
    if ptr_is_null(name) != 0:
        return null()
    cached = pcc_cached_name_key(name)
    if ptr_is_null(cached) == 0:
        py_incref(cached)
        return cached
    return py_str_new(name, strlen(name))


def _instance_fields_dict_load(fields_dict, cls, idx: int):
    """Field `idx` from the dict holding the fields (a new reference), or
    NULL when the dict has no such key (an unbound field)."""
    names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    if ptr_is_null(names) != 0 or _field_is_base_slot(cls, idx) != 0:
        return null()
    name = load_ptr(names, idx * C_POINTER_SIZE)
    if ptr_is_null(name) != 0:
        return null()
    found = stack_alloc(C_POINTER_SIZE)
    store_ptr(found, 0, null())
    status: int = pcc_dict_get_name_bytes(fields_dict, name, strlen(name), found)
    if status == 1:
        return load_ptr(found, 0)
    if status == 0:
        return null()
    # A key whose equality may run code takes the general probe.
    key = _field_name_key(cls, idx)
    if ptr_is_null(key) != 0:
        return null()
    got = py_dict_get(fields_dict, key)
    py_decref(key)
    return got


def _instance_fields_dict_store(fields_dict, cls, idx: int, value) -> int:
    """Bind (or with NULL `value`, unbind) field `idx` in the dict holding
    the fields. Returns 0, or -1 when an unbind found nothing bound."""
    key = _field_name_key(cls, idx)
    if ptr_is_null(key) != 0:
        return -1
    rc: int = 0
    if ptr_is_null(value) != 0:
        rc = py_dict_del(fields_dict, key)
    else:
        py_dict_set(fields_dict, key, value)
        if py_err_occurred() != 0:
            rc = -1
    py_decref(key)
    return rc


def _instance_moved_field_store(inst, fields_dict, cls, idx: int, value) -> int:
    """Store field ``idx`` of an instance whose fields moved to
    ``fields_dict``, or with NULL ``value`` delete it. A base's slot stays
    where it is."""
    if _field_is_base_slot(cls, idx) == 0:
        return _instance_fields_dict_store(fields_dict, cls, idx, value)
    offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE
    if ptr_is_null(value) == 0:
        pcc_gc_store_field_ptr(inst, ptr_add(inst, offset), value)
        return 0
    if _instance_field_clear(inst, offset) != 1:
        py_raise_owned(py_exc_new(6, load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE)))
        return -1
    return 0


def _class_keeps_fields_out_of_dict(cls) -> int:
    """1 for classes whose `__dict__` leaves the fixed fields in place: their
    fields are all `__slots__` slots, whose values CPython keeps out of the
    instance `__dict__`."""
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    return 1 if (flags & _SLOT_FIELDS_CLASS_FLAG) != 0 else 0


def _instance_materialize_dict(inst):
    """`inst.__dict__` (borrowed), or NULL: the instance dict, holding the
    bound fixed fields from now on (see _DICT_INSTANCE_FIELDS_FLAG).

    Fields come first, in layout order, then the attributes the dict already
    held. A field a racing writer bound after the mark is moved again here.
    """
    dyn = _instance_dynamic_dict(inst, 1)
    if ptr_is_null(dyn) != 0:
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if _class_keeps_fields_out_of_dict(cls) != 0:
        return dyn
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    marked: int = 0
    if (load_i32(dyn, PYOBJECTHEADER_FLAGS_OFFSET) & _DICT_INSTANCE_FIELDS_FLAG) != 0:
        marked = 1
    target = dyn
    if marked == 0 and py_dict_len(dyn) != 0:
        # Rebuild the existing attributes after the fields in a fresh dict,
        # then copy that order back into the instance's own dict object.
        target = py_dict_new()
        if ptr_is_null(target) != 0:
            return null()
    i: int = 0
    while i < n_fields:
        value = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + i * C_POINTER_SIZE))
        if ptr_is_null(value) == 0 and _field_is_base_slot(cls, i) == 0:
            if _instance_fields_dict_store(target, cls, i, value) != 0:
                if ptr_eq(target, dyn) == 0:
                    py_decref(target)
                return null()
        i = i + 1
    if ptr_eq(target, dyn) == 0:
        py_dict_update(target, dyn)
        py_dict_clear(dyn)
        py_dict_update(dyn, target)
        py_decref(target)
        if py_err_occurred() != 0:
            return null()
    if marked == 0:
        atomic_rmw_i32("or", dyn, PYOBJECTHEADER_FLAGS_OFFSET, _DICT_INSTANCE_FIELDS_FLAG, "release")
    # The dict holds every bound field but the slots of the bases; empty
    # the others.
    i = 0
    while i < n_fields:
        offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + i * C_POINTER_SIZE
        if (ptr_is_null(pcc_gc_load_ptr(inst, ptr_add(inst, offset))) == 0
                and _field_is_base_slot(cls, i) == 0):
            if _instance_field_clear(inst, offset) < 0:
                return null()
        i = i + 1
    return pcc_gc_load_ptr(inst, _dynamic_attr_slot(inst))


@c_abi_export("py_instance_fields_in_dict")
def py_instance_fields_in_dict(inst) -> int:
    """1 when `inst` keeps its field-named attributes in its marked dict."""
    if not _ptr_is_instance(inst):
        return 0
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(_instance_fields_dict(inst, cls)) != 0:
        return 0
    return 1


@c_abi_export("py_dict_mark_instance_fields")
def py_dict_mark_instance_fields(d) -> None:
    """Mark a copied instance dict that holds its instance's fields."""
    if ptr_is_null(d) != 0:
        return
    atomic_rmw_i32("or", d, PYOBJECTHEADER_FLAGS_OFFSET, _DICT_INSTANCE_FIELDS_FLAG, "release")


def _instance_dict_of(inst, cls):
    """The instance dict of a validated instance of `cls` (borrowed), or NULL:
    `_dynamic_attr_slot` without validating `inst` a second time."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
        return null()
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    return pcc_gc_load_ptr(
        inst,
        ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + n_fields * C_POINTER_SIZE),
    )


def _instance_dict_attr(inst, cls, name):
    """`name` from the instance's own dict (a new reference), or NULL, for an
    ABSENT outcome: the class already answered nothing."""
    dyn = _instance_dict_of(inst, cls)
    if ptr_is_null(dyn) != 0:
        return null()
    cached = pcc_cached_name_key(name)
    if ptr_is_null(cached) == 0:
        return py_dict_get(dyn, cached)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return null()
    got = py_dict_get(dyn, key)
    py_decref(key)
    return got


_INSTANCE_LOOKUP_CUSTOM = 2
_INSTANCE_LOOKUP_VARS = 3
_INSTANCE_LOOKUP_GETATTR = 4
_INSTANCE_LOOKUP_GENERIC = 5


@c_abi_export("py_instance_vars")
def py_instance_vars(inst):
    if not _ptr_is_instance(inst):
        py_raise_owned(py_exc_new(3, cstr("vars() argument has no __dict__")))
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if not _ptr_is_class(cls):
        py_raise_owned(py_exc_new(3, cstr("vars() argument has no __dict__")))
        return null()
    if _builtin_member_code(cls, cstr("__dict__")) == 4:
        # slice and the lazy builtin iterators keep their state in
        # private fields and have no __dict__.
        py_raise_owned(py_exc_new(3, cstr("vars() argument must have __dict__ attribute")))
        return null()
    if _class_is_structseq(cls):
        py_raise_owned(py_exc_new(3, cstr("vars() argument has no __dict__")))
        return null()
    if (_class_keeps_fields_out_of_dict(cls) == 0
            or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _SLOT_FIELDS_CLASS_FLAG) != 0):
        # vars(obj) is obj.__dict__ itself, live over the fields; slot
        # fields stay out of it.
        live = _instance_materialize_dict(inst)
        if ptr_is_null(live) == 0:
            py_incref(live)
            return live
        if py_err_occurred() != 0:
            return null()
        if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
            py_raise_owned(py_exc_new(3, cstr("vars() argument must have __dict__ attribute")))
            return null()
    out = py_dict_new()
    if ptr_is_null(out) != 0:
        return null()
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    field_names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    fields = ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET)
    i: int = 0
    while i < n_fields:
        field_name = null()
        if ptr_is_null(field_names) == 0:
            field_name = load_ptr(field_names, i * C_POINTER_SIZE)
        if ptr_is_null(field_name) == 0:
            value = pcc_gc_load_ptr(
                inst, ptr_add(fields, i * C_POINTER_SIZE)
            )
            if ptr_is_null(value) == 0:
                key = py_str_new(field_name, strlen(field_name))
                if ptr_is_null(key) != 0:
                    py_decref(out)
                    return null()
                py_dict_set(out, key, value)
                py_decref(key)
        i = i + 1
    dyn = _instance_dynamic_dict(inst, 0)
    if ptr_is_null(dyn) == 0:
        py_dict_update(out, dyn)
    return out


@c_abi_export("py_obj_vars")
def py_obj_vars(o):
    if ptr_is_null(o) != 0:
        py_raise_owned(py_exc_new(3, cstr("vars() argument has no __dict__")))
        return null()
    if is_tagged_int(o) != 0:
        py_raise_owned(py_exc_new(3, cstr("vars() argument has no __dict__")))
        return null()
    if _ptr_is_instance(o):
        return _instance_lookup_rooted(
            o, -1, cstr("__dict__"), _INSTANCE_LOOKUP_VARS,
        )
    if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_EXC:
        return py_exc_dict(o, 1)
    if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        return py_obj_getattr(o, cstr("__dict__"))
    if _ptr_is_class(o):
        attrs = _class_vars_proxy(o)
        if ptr_is_null(attrs) == 0 or py_err_occurred() != 0:
            return attrs
    if _is_c_object(o) != 0 or pcc_capi_is_type_object_value(o) != 0:
        found = py_obj_getattr(o, cstr("__dict__"))
        if ptr_is_null(found) == 0 or py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
            return found
        py_clear_exception()
    py_raise_owned(py_exc_new(3, cstr("vars() argument must have __dict__ attribute")))
    return null()


def _public_members(attrs):
    """NEW dict: ``attrs`` without the ``__pcc_`` entries, which a compiled
    dataclass keeps for pcc's own dataclasses module."""
    shown = py_dict_new()
    pair = stack_alloc(2 * C_POINTER_SIZE)
    position: int = 0
    while ptr_is_null(shown) == 0 and position >= 0:
        store_ptr(pair, 0, null())
        store_ptr(pair, C_POINTER_SIZE, null())
        position = py_dict_entry_step(attrs, position, 1, pair, ptr_add(pair, C_POINTER_SIZE))
        if position >= 0:
            key = load_ptr(pair, 0)
            text = null()
            if is_tagged_int(key) == 0 and load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                text = py_str_utf8(key)
            private: int = 0
            if ptr_is_null(text) == 0 and strlen(text) > 6 and load_i32(text, 0) == 0x63705F5F:  # "__pc"
                private = 1 if load_i8(text, 4) == 99 and load_i8(text, 5) == 95 else 0
            if private == 0:
                py_dict_set(shown, key, load_ptr(pair, C_POINTER_SIZE))
            py_decref(key)
            py_decref(load_ptr(pair, C_POINTER_SIZE))
            position = position + 1
    return shown


@c_abi_export("py_class_body_namespace")
def py_class_body_namespace(cls):
    """NEW view of the namespace of a class whose body runs. What __dict__ of
    the finished class also shows depends on names the body can still bind.
    NULL ``cls``: its creation failed, and the exception stays."""
    if ptr_is_null(cls) != 0:
        return null()
    namespace = _class_body_vars(cls)
    if ptr_is_null(namespace) != 0:
        return null()
    view = py_mappingproxy_new(namespace)
    py_decref(namespace)
    return view


def _class_vars_proxy(cls):
    """``cls.__dict__``: a read-only view of its namespace. NEW reference."""
    namespace = _class_vars(cls)
    if ptr_is_null(namespace) != 0:
        return null()
    view = py_mappingproxy_new(namespace)
    py_decref(namespace)
    return view


def _dataclass_objects_made(cls) -> int:
    """Have the objects that the dataclasses module keeps in a compiled
    dataclass made. 0 with the exception."""
    fields = cstr("__dataclass_fields__")
    if _class_own_member(cls, fields) == 0:
        made = pcc_dataclass_fields(cls, null(), fields, cstr("_declared_of"))
        if ptr_is_null(made) == 0:
            py_decref(made)
    params = cstr("__dataclass_params__")
    if _class_own_member(cls, params) == 0 and py_err_occurred() == 0:
        made = pcc_dataclass_fields(cls, null(), params, cstr("_params_of"))
        if ptr_is_null(made) == 0:
            py_decref(made)
    return 1 if py_err_occurred() == 0 else 0


def _class_vars(cls):
    """The class's own namespace, the descriptors of its slots, ``__dict__``
    and ``__weakref__`` included, as a dict that nothing may write. NEW
    reference."""
    if pcc_class_layout_members_fill(cls) != 0:
        return null()
    return _class_body_vars(cls)


def _class_body_vars(cls):
    """_class_vars without what the layout of the instances adds."""
    if pcc_class_slot_members_fill(cls) != 0:
        return null()
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        attrs = py_class_attrs_dict(cls, 1)
    if ptr_is_null(attrs) != 0 or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        if ptr_is_null(attrs) == 0:
            if _class_own_member(cls, cstr("__pcc_dataclass_fields__")) != 0:
                if _dataclass_objects_made(cls) == 0:
                    return null()
                return _public_members(attrs)
            py_incref(attrs)
        return attrs
    # A builtin class changes only while its module defines it: the namespace
    # stays with the class, under a private name, until it has another size.
    kept_key = py_str_new(cstr("__pcc_vars__"), 12)
    if ptr_is_null(kept_key) != 0:
        return null()
    names: int = py_dict_len(attrs)
    kept = py_dict_get(attrs, kept_key)
    if ptr_is_null(kept) != 0:
        names = names + 1  # with the kept one
    else:
        size = py_tuple_get(kept, 1)
        merged = null()
        if py_int_to_i64(size, null()) == names:
            merged = py_tuple_get(kept, 0)
        py_decref(size)
        py_decref(kept)
        if ptr_is_null(merged) == 0:
            py_decref(kept_key)
            return merged
    merged = _builtin_class_vars(cls, attrs)
    kept = null() if ptr_is_null(merged) != 0 else py_tuple_new(2)
    if ptr_is_null(kept) == 0:
        size = py_int_from_i64(names)
        py_tuple_set_item(kept, 0, merged)
        py_tuple_set_item(kept, 1, size)
        py_dict_set(attrs, kept_key, kept)
        py_decref(size)
        py_decref(kept)
    py_decref(kept_key)
    return merged


def _builtin_class_vars(cls, attrs):
    """NEW dict of a builtin class's namespace: ``attrs``, the members that
    live beside the class (vars(list)) and its descriptors."""
    members = null()
    index: int = _builtin_namespace_index(cls)
    if index >= 0:
        members = pcc_class_builtin_namespace(index)
    elif ptr_eq(cls, _object_root()) != 0:
        members = pcc_class_object_namespace()
    if py_err_occurred() != 0:
        return null()
    descriptors = pcc_builtin_attributes(cls)
    if py_err_occurred() != 0:
        return null()
    own = _public_members(attrs)
    merged = own
    if ptr_is_null(members) == 0 and ptr_is_null(own) == 0:
        merged = py_dict_new()
        if ptr_is_null(merged) == 0:
            py_dict_update(merged, members)
            py_dict_update(merged, own)
        py_decref(own)
    doc = _builtin_class_text(cls, 2)
    if ptr_is_null(merged) == 0:
        if ptr_is_null(descriptors) == 0:
            py_dict_update(merged, descriptors)
        if ptr_is_null(doc) == 0:
            key = py_str_new(cstr("__doc__"), 7)
            py_dict_set(merged, key, doc)
            py_decref(key)
    if ptr_is_null(doc) == 0:
        py_decref(doc)
    return merged


@c_abi_export("pcc_class_slot_exchange")
def _class_slot_exchange(inst, idx: int, value, operation: int) -> c_ptr:
    """A slot descriptor's read (``operation`` 0), store (1) or deletion (2)
    of field ``idx``, whatever a subclass defines under its name: the value
    or None, NEW."""
    none = global_load_ptr("py_None")
    offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE
    if operation == 1:
        pcc_gc_store_field_ptr(inst, ptr_add(inst, offset), value)
        py_incref(none)
        return none
    if operation == 0:
        out = stack_alloc(C_POINTER_SIZE)
        if _instance_field_load(inst, offset, out) != 0:
            return null()
        if ptr_is_null(load_ptr(out, 0)) == 0:
            return load_ptr(out, 0)
    elif _instance_field_clear(inst, offset) == 1:
        py_incref(none)
        return none
    if py_err_occurred() == 0:
        cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
        name = load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE)
        if operation == 0:
            _object_missing_attribute(inst, name, cstr("'"))
        else:
            py_raise_owned(py_exc_new(6, name))
    return null()


@c_abi_export("pcc_class_attr_lookup_in_mro")
def _class_attr_lookup_in_mro(cls, name):
    if not _ptr_is_class(cls):
        return null()
    if ptr_is_null(name) != 0:
        return null()
    cls = cls
    # The cache owns its key; an uncached key is this lookup's own.
    owned: int = 0
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return null()
        owned = 1
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    container: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS
    dict_base = _class_dict_base(cls)
    exception: int = _exception_defines(cls, name)
    found = null()
    i: int = 0
    while ptr_is_null(found) != 0 and i < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, i * 8))
        if ptr_is_null(dict_base) == 0 and ptr_eq(m, dict_base) != 0 and _dict_defines(name) != 0:
            i = n_mro
        elif exception != 0 and _exception_answers(m, name) != 0:
            i = n_mro
        elif (ptr_is_null(m) == 0 and container != 0
              and _container_namespace_index(m) >= _DESCRIPTOR_NAMESPACE
              and pcc_descriptor_is_attribute(name) != 0):
            # What a property, staticmethod or classmethod reads from its
            # object, the instance of a subclass reads the same way.
            attrs = pcc_builtin_attributes(m)
            if ptr_is_null(attrs) == 0:
                found = py_dict_get(attrs, key)
        elif ptr_is_null(m) == 0:
            attrs = py_class_attrs_dict(m, 0)
            if ptr_is_null(attrs) == 0:
                found = py_dict_get(attrs, key)
                if pcc_is_slot_member(found) != 0:
                    # An instance reaches its slot by the field, and a read
                    # from the class asks pcc_class_slot_member.
                    py_decref(found)
                    found = null()
        i = i + 1
    if i > 1 and ptr_is_null(found) == 0 and _slot_precedes(cls, mro, i - 1, name) != 0:
        # The slot of a subclass replaces what a base has under its name.
        py_decref(found)
        found = null()
    if owned != 0:
        py_decref(key)
    if _strs_eq(name, cstr("__qualname__")) != 0 and _member_tag(found) == PY_TYPE_STR:
        # type.__new__ takes it out of the namespace: _class_qualname reads it
        # for the class itself, and neither a subclass nor an instance has it.
        # A builtin descriptor class has a property of the name.
        py_decref(found)
        return null()
    if ptr_eq(found, global_load_ptr("py_None")) != 0 and _strs_eq(name, cstr("__doc__")) != 0:
        return _generated_doc(pcc_gc_load_ptr(cls, ptr_add(mro, (i - 1) * 8)), found)
    if _strs_eq(name, cstr("__dataclass_fields__")) != 0:
        return pcc_dataclass_fields(cls, found, name, cstr("_declared_of"))
    if _strs_eq(name, cstr("__dataclass_params__")) != 0:
        return pcc_dataclass_fields(cls, found, name, cstr("_params_of"))
    return found


def _slot_precedes(cls, mro, count: int, name) -> int:
    """Whether one of the first ``count`` classes of ``mro`` has the slot ``name``."""
    if _lookup_field_index(cls, name) < 0:
        return 0
    index: int = 0
    while index < count:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if (ptr_is_null(m) == 0 and _class_own_member(m, cstr("__slots__")) != 0
                and _slots_declare(m, name) != 0):
            return 1
        index = index + 1
    return 0


def _slot_hides(cls, name) -> int:
    """Whether a class of ``cls``'s MRO has the slot ``name`` before any class
    has a method of that name. The method of a builtin base comes later."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            if _class_own_member(m, cstr("__slots__")) != 0 and _slots_declare(m, name) != 0:
                return 1
            if _class_method_alias_index(m, name) >= 0:
                return 0
        index = index + 1
    return 0


def _generated_doc(owner, absent):
    """The docstring of a class whose namespace has None for it: a builtin's
    text, the one that a dataclass generates when it is first read, or
    ``absent``. A dataclass keeps the text, as in CPython."""
    if (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        doc = _builtin_class_text(owner, 2)
        if ptr_is_null(doc) != 0:
            return absent if py_err_occurred() == 0 else null()
        py_decref(absent)
        return doc
    doc = py_dataclass_doc(owner)
    if ptr_is_null(doc) != 0:
        return absent if py_err_occurred() == 0 else null()
    py_class_setattr_raw(owner, cstr("__doc__"), doc)
    py_decref(absent)
    return doc


# The numbers of these names in py_class_special's table.
_SPECIAL_GET = 18
_SPECIAL_SET = 19
_SPECIAL_DELETE = 20


def _descriptor_method(descriptor, name, which: int):
    if ptr_is_null(descriptor) != 0:
        return null()
    if is_tagged_int(descriptor) != 0:
        return null()
    if not _ptr_is_instance(descriptor):
        return null()
    desc_cls = pcc_gc_load_ptr(
        descriptor,
        ptr_add(descriptor, PYINSTANCEOBJECT_CLS_OFFSET),
    )
    if pcc_class_lacks_special(desc_cls, which) != 0:
        return null()
    return _class_lookup_in_mro(desc_cls, name)


@c_abi_export("pcc_class_own_method")
def _own_method(cls, name):
    """BORROW ``name`` from the method table of ``cls`` itself, or NULL."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    methods = load_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET)
    index: int = 0
    while index < count:
        entry: int = index * PYCLASSMETHOD_SIZE
        if _strs_eq(load_ptr(methods, entry + PYCLASSMETHOD_NAME_OFFSET), name) != 0:
            return load_ptr(methods, entry + PYCLASSMETHOD_FUNC_OFFSET)
        index = index + 1
    return null()


@c_abi_export("py_class_own_attribute")
def py_class_own_attribute(cls, name):
    """NEW value of ``vars(cls)[name]``, the bases left out; NULL without an
    exception when the class has no such name.

    A C type's MRO lists pcc and builtin classes beside C types, and its
    lookup asks each of them in turn (py_capi_type_descriptor_runtime).
    """
    if not _ptr_is_class(cls) or ptr_is_null(name) != 0:
        return null()
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) == 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return null()
        found = py_dict_get(attrs, key)
        py_decref(key)
        if ptr_is_null(found) == 0 or py_err_occurred() != 0:
            return found
    method = _own_method(cls, name)
    if ptr_is_null(method) == 0:
        # The table also dispatches native callbacks. Only an object can
        # supply an owned Python attribute or a Python-defined C slot.
        if not _ptr_can_have_header(method):
            return null()
        py_incref(method)
        return method
    if ptr_eq(cls, _object_root()) != 0:
        return _object_namespace_get(name)
    index: int = _builtin_namespace_index(cls)
    if index >= 0:
        return _builtin_namespace_get(index, name)
    return null()


@c_abi_export("py_descriptor_is_data")
def py_descriptor_is_data(value) -> int:
    """Whether ``value`` is a property or an instance with __set__ or __delete__."""
    if _descriptor_is_data(value):
        return 1
    return 0


@c_abi_export("py_descriptor_get")
def py_descriptor_get(value, obj, owner):
    """NEW result of reading the class attribute ``value`` through ``obj``, or
    through the class ``owner`` when ``obj`` is NULL: ``value`` itself when it
    is no descriptor."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return value
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        if ptr_is_null(obj) == 0 and py_func_kind(value) == 0:
            # The bound method takes its name from the function (+72).
            return py_instance_bind_method(value, obj, load_ptr(value, 72))
        py_incref(value)
        return value
    receiver = obj
    if ptr_is_null(obj) != 0:
        receiver = global_load_ptr("py_None")
    result = _descriptor_call_get(value, receiver, owner)
    if ptr_is_null(result) == 0 or py_err_occurred() != 0:
        return result
    py_incref(value)
    return value


@c_abi_export("py_descriptor_set")
def py_descriptor_set(descriptor, obj, value) -> int:
    """Store ``value`` through a data descriptor, or delete when it is NULL."""
    status: int = 0
    missing = cstr("__set__")
    if ptr_is_null(value) != 0:
        missing = cstr("__delete__")
        status = _descriptor_call_delete(descriptor, obj)
    else:
        status = _descriptor_call_set(descriptor, obj, value)
    if status != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(6, missing))  # PY_EXC_ATTRIBUTEERROR
    return status


@c_abi_export("pcc_class_is_extension_value")
def _is_extension_value(value) -> bool:
    """Whether ``value``, a header object or tagged int, is an instance of a C
    extension type: its descriptor methods are type slots."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return False
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag < PY_TYPE_CEXT_TAG_BASE:
        return False
    return pcc_capi_is_cext_type_tag(tag) != 0


def _extension_descriptor_get(descriptor, obj, owner):
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        obj = null()
    return pcc_capi_value_descr_get(descriptor, obj, owner)


@c_abi_export("pcc_class_descriptor_is_data")
def _descriptor_is_data(descriptor) -> bool:
    if _is_extension_value(descriptor):
        return pcc_capi_value_is_data_descriptor(descriptor) != 0
    if ptr_is_null(descriptor) == 0:
        if is_tagged_int(descriptor) == 0:
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
                return True
    if ptr_is_null(_descriptor_method(descriptor, cstr("__set__"), _SPECIAL_SET)) == 0:
        return True
    if ptr_is_null(_descriptor_method(descriptor, cstr("__delete__"), _SPECIAL_DELETE)) == 0:
        return True
    return pcc_slot_descriptor_kind(descriptor) >= 0


def _descriptor_function_call(function, count: int, first, second, third, operation):
    """``function`` called with the first ``count`` of three words, for the
    protocol method that ``operation`` names: a NEW result, or NULL with an
    exception."""
    words = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(words, 0, first)
    store_ptr(words, C_POINTER_SIZE, second)
    store_ptr(words, 2 * C_POINTER_SIZE, third)
    index: int = 0
    if (py_err_occurred() == 0 and is_tagged_int(function) == 0
            and load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC):
        # A function of the program takes the words as they are. It can drop
        # the last name of each of them, and of itself.
        handled = stack_alloc(8)
        store_i64(handled, 0, 0)
        sources = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(sources, 0, ptr_add(words, C_POINTER_SIZE))
        store_ptr(sources, C_POINTER_SIZE, ptr_add(words, 2 * C_POINTER_SIZE))
        py_incref(function)
        while index < count:
            py_incref(load_ptr(words, index * C_POINTER_SIZE))
            index = index + 1
        out = py_func_try_vector_call_method_roots(function, first, sources if count > 1 else null(), count - 1, handled)
        while index > 0:
            index = index - 1
            py_decref(load_ptr(words, index * C_POINTER_SIZE))
        py_decref(function)
        if load_i64(handled, 0) != 0:
            return _class_require_result(
                out, operation, cstr("class callback returned NULL without setting an exception"))
    args = py_tuple_new(count)
    if ptr_is_null(args) != 0:
        return _class_require_result(
            null(), cstr("py_tuple_new"), cstr("class callback argument tuple allocation failed"))
    while index < count:
        py_tuple_set_item(args, index, load_ptr(words, index * C_POINTER_SIZE))
        index = index + 1
    out = py_obj_call(function, args, global_load_ptr("py_None"))
    _class_require_result(out, operation, cstr("class callback returned NULL without setting an exception"))
    py_decref(args)
    return out


@c_abi_export("pcc_class_descriptor_call_get")
def _descriptor_call_get(descriptor, obj, owner):
    if _is_extension_value(descriptor):
        return _extension_descriptor_get(descriptor, obj, owner)
    if ptr_is_null(descriptor) == 0:
        if is_tagged_int(descriptor) == 0:
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASSMETHOD:
                return _classmethod_bind(descriptor, owner)
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STATICMETHOD:
                func = pcc_gc_load_ptr(
                    descriptor, ptr_add(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET)
                )
                py_incref(func)
                return func
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
                fget = pcc_gc_load_ptr(
                    descriptor,
                    ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET),
                )
                if ptr_eq(obj, global_load_ptr("py_None")) != 0:
                    py_incref(descriptor)
                    return descriptor
                if ptr_is_null(fget) != 0:
                    _property_raise_missing(descriptor, obj, cstr(" object has no getter"))
                    return null()
                return _descriptor_function_call(fget, 1, obj, null(), null(), cstr("property __get__"))
    method = _descriptor_method(descriptor, cstr("__get__"), _SPECIAL_GET)
    if ptr_is_null(method) != 0:
        return pcc_slot_descriptor_access(descriptor, obj, null(), 0)
    return _descriptor_function_call(method, 3, descriptor, obj, owner, cstr("descriptor __get__"))


def _slot_descriptor_store(descriptor, obj, value, missing) -> int:
    """Store through a descriptor whose class has no method ``missing``: one
    of py_slot_members' own, or AttributeError."""
    operation: int = 1 if ptr_is_null(value) == 0 else 2
    stored = pcc_slot_descriptor_access(descriptor, obj, value, operation)
    if ptr_is_null(stored) == 0:
        py_decref(stored)
        return 0
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(6, missing))
    return -1


@c_abi_export("pcc_class_descriptor_call_set")
def _descriptor_call_set(descriptor, obj, value) -> int:
    if _is_extension_value(descriptor):
        return pcc_capi_value_descr_set(descriptor, obj, value)
    if ptr_is_null(descriptor) == 0:
        if is_tagged_int(descriptor) == 0:
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
                fset = pcc_gc_load_ptr(
                    descriptor,
                    ptr_add(descriptor, PYPROPERTYOBJECT_FSET_OFFSET),
                )
                if ptr_is_null(fset) != 0:
                    _property_raise_missing(descriptor, obj, cstr(" object has no setter"))
                    return -1
                out = _descriptor_function_call(fset, 2, obj, value, null(), cstr("property __set__"))
                if ptr_is_null(out) != 0:
                    return -1
                py_decref(out)
                return 0
    method = _descriptor_method(descriptor, cstr("__set__"), _SPECIAL_SET)
    if ptr_is_null(method) != 0:
        return _slot_descriptor_store(descriptor, obj, value, cstr("__set__"))
    out = _descriptor_function_call(method, 3, descriptor, obj, value, cstr("descriptor __set__"))
    if ptr_is_null(out) != 0:
        return -1
    py_decref(out)
    return 0


@c_abi_export("pcc_class_descriptor_call_delete")
def _descriptor_call_delete(descriptor, obj) -> int:
    if _is_extension_value(descriptor):
        return pcc_capi_value_descr_set(descriptor, obj, null())
    if ptr_is_null(descriptor) == 0:
        if is_tagged_int(descriptor) == 0:
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
                fdel = pcc_gc_load_ptr(
                    descriptor,
                    ptr_add(descriptor, PYPROPERTYOBJECT_FDEL_OFFSET),
                )
                if ptr_is_null(fdel) != 0:
                    _property_raise_missing(descriptor, obj, cstr(" object has no deleter"))
                    return -1
                out = _descriptor_function_call(fdel, 1, obj, null(), null(), cstr("property __delete__"))
                if ptr_is_null(out) != 0:
                    return -1
                py_decref(out)
                return 0
    method = _descriptor_method(descriptor, cstr("__delete__"), _SPECIAL_DELETE)
    if ptr_is_null(method) != 0:
        return _slot_descriptor_store(descriptor, obj, null(), cstr("__delete__"))
    out = _descriptor_function_call(method, 2, descriptor, obj, null(), cstr("descriptor __delete__"))
    if ptr_is_null(out) != 0:
        return -1
    py_decref(out)
    return 0


def _classmethod_bind(descriptor, cls):
    if ptr_is_null(descriptor) != 0 or ptr_is_null(cls) != 0:
        return null()
    if (
        is_tagged_int(descriptor) != 0
        or load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        != PY_TYPE_CLASSMETHOD
    ):
        return descriptor
    func = pcc_gc_load_ptr(
        descriptor,
        ptr_add(descriptor, PYCLASSMETHODOBJECT_FUNC_OFFSET),
    )
    if ptr_is_null(func) != 0:
        return null()
    name = null()
    if _ptr_can_have_header(func) and load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        name = load_ptr(func, 72)
    return py_instance_bind_method(func, cls, name)


@c_abi_export("py_class_method_for_call")
def py_class_method_for_call(cls, name, out_self):
    """What an immediate call of ``cls.name`` calls, a NEW reference; NULL
    without an exception when the ordinary attribute read has to answer.

    A classmethod's compiled function comes with ``cls`` stored in
    ``*out_self``, its first argument, instead of a bound method. A static
    method's function and a plain function come as the attribute read gives
    them. Only a program's class with no metaclass of its own qualifies."""
    if load_i8(name, 0) == 95 and load_i8(name, 1) == 95:
        # type's own data descriptors, such as __bases__, answer first.
        return null()
    if not _ptr_is_class(cls) or ptr_is_null(_metaclass(cls)) == 0:
        return null()
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return null()
    value = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(value) != 0:
        return null()
    tag: int = 0
    if is_tagged_int(value) == 0:
        tag = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FUNC:
        return value
    func = null()
    if tag == PY_TYPE_CLASSMETHOD:
        func = pcc_gc_load_ptr(value, ptr_add(value, PYCLASSMETHODOBJECT_FUNC_OFFSET))
    elif tag == PY_TYPE_STATICMETHOD:
        func = pcc_gc_load_ptr(value, ptr_add(value, PYSTATICMETHODOBJECT_FUNC_OFFSET))
    if not _ptr_can_have_header(func) or load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        py_decref(value)
        return null()
    if tag == PY_TYPE_CLASSMETHOD:
        if _function_binds_instance(func) == 0 or ptr_is_null(py_native_member_owner(func)) == 0:
            # A native member's argument errors name the class it was bound
            # to: F.fromhex() for a subclass F of float.
            py_decref(value)
            return null()
        store_ptr(out_self, 0, cls)
    py_incref(func)
    py_decref(value)
    return func


@c_abi_export("pcc_class_metaclass")
def _metaclass(cls):
    if not _ptr_is_class(cls):
        return null()
    metaclass = pcc_gc_load_ptr(cls, ptr_add(cls, PYCLASSOBJECT_METACLASS_OFFSET))
    if not _ptr_is_class(metaclass):
        return null()
    return metaclass


@c_abi_export("pcc_class_object_new_cache_mutex")
def _object_new_cache_mutex() -> c_ptr:
    slot = global_addr("pcc_object_new_cache_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate) != 0:
        return null()
    installed: int = atomic_cas_i64(
        slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire"
    )
    if installed != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(installed)
    return candidate


@c_abi_export("pcc_class_object_allocator_supports_class")
def _object_allocator_supports_class(cls) -> bool:
    """An ordinary class layout, excluding other builtin allocation owners."""
    if not _ptr_is_class(cls):
        return False
    cls = cls
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    root = global_load_ptr("py_object_root_cache")
    found_root: int = 0
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            builtin_tag: int = py_builtin_type_class_tag(owner)
            # -1 is object, -2 is an ordinary user class. Other builtin
            # classes (-3 super, -6 frozenset) need their allocator; object
            # layout is not a fallback.
            if builtin_tag >= PY_TYPE_NONE or builtin_tag == -3 or builtin_tag == -6:
                return False
            if _is_builtin_exception_class(owner) != 0:
                return False
            if ptr_eq(owner, root) != 0:
                found_root = 1
        index = index + 1
    return found_root != 0


@c_abi_export("pcc_class_object_new_signature_formal")
def _object_new_signature_formal(names, kinds, has_defaults, defaults, index: int, name, kind: int) -> bool:
    name_obj = py_str_new(name, strlen(name))
    if ptr_is_null(name_obj) != 0:
        return False
    py_tuple_set_item(names, index, name_obj)
    py_tuple_set_item(kinds, index, py_int_from_i64(kind))
    py_tuple_set_item(has_defaults, index, py_bool_from_bit(0))
    py_tuple_set_item(defaults, index, global_load_ptr("py_None"))
    py_decref(name_obj)
    return py_err_occurred() == 0


@c_abi_export("pcc_class_object_new_captures")
def _object_new_captures() -> c_ptr:
    return _object_member_captures(cstr("cls"))


@c_abi_export("pcc_class_signature_captures")
def _signature_captures(names, kinds, has_defaults, defaults) -> c_ptr:
    """NEW captures of a function without cells that carries this signature."""
    held = py_tuple_new(0)
    wrapper = _signature_captures_holding(held, names, kinds, has_defaults, defaults)
    py_decref(held)
    return wrapper


def _signature_captures_holding(held, names, kinds, has_defaults, defaults) -> c_ptr:
    """NEW captures that carry the tuple ``held`` and this signature."""
    if ptr_is_null(held):
        return null()
    wrapper = null()
    signature = py_tuple_new(5)
    if ptr_is_null(signature) == 0:
        magic = py_str_new(cstr("__pcc_func_signature_v1__"), 25)
        if ptr_is_null(magic) == 0:
            py_tuple_set_item(signature, 0, magic)
            py_tuple_set_item(signature, 1, names)
            py_tuple_set_item(signature, 2, kinds)
            py_tuple_set_item(signature, 3, has_defaults)
            py_tuple_set_item(signature, 4, defaults)
            py_decref(magic)
            wrapper = py_tuple_new(2)
            if ptr_is_null(wrapper) == 0:
                py_tuple_set_item(wrapper, 0, held)
                py_tuple_set_item(wrapper, 1, signature)
    py_decref(signature)
    return wrapper


@c_abi_export("pcc_class_object_member_captures")
def _object_member_captures(first) -> c_ptr:
    return _open_signature_captures(first, py_tuple_new(0))


@c_abi_export("py_builtin_member_captures_of")
def py_builtin_member_captures_of(cls) -> c_ptr:
    """py_builtin_member_captures, and the entry reads ``cls`` in its
    captures."""
    held = py_tuple_new(1)
    if ptr_is_null(held) == 0:
        py_tuple_set_item(held, 0, cls)
    return _open_signature_captures(cstr("self"), held)


def _exception_new_captures(owner) -> c_ptr:
    """The captures of ``owner.__new__``: its entry reads ``owner``."""
    held = py_tuple_new(1)
    if ptr_is_null(held) == 0:
        py_tuple_set_item(held, 0, owner)
    return _open_signature_captures(cstr("cls"), held)


def _open_signature_captures(first, held) -> c_ptr:
    """Captures of ``(first, /, *args, **kwargs)`` with ``held``, a NEW tuple this takes."""
    # The ordinary native function binder owns positional-only ``first``,
    # *args and **kwargs. Use its existing signature format, without a
    # builtin-only keyword or argument transport.
    names = py_tuple_new(3)
    kinds = py_tuple_new(3)
    has_defaults = py_tuple_new(3)
    defaults = py_tuple_new(3)
    wrapper = null()
    if ptr_is_null(names) == 0 and ptr_is_null(kinds) == 0 and ptr_is_null(has_defaults) == 0 and ptr_is_null(defaults) == 0:
        if _object_new_signature_formal(names, kinds, has_defaults, defaults, 0, first, 1):
            if _object_new_signature_formal(names, kinds, has_defaults, defaults, 1, cstr("args"), 3):
                if _object_new_signature_formal(names, kinds, has_defaults, defaults, 2, cstr("kwargs"), 4):
                    wrapper = _signature_captures_holding(held, names, kinds, has_defaults, defaults)
    py_decref(held)
    py_decref(defaults)
    py_decref(has_defaults)
    py_decref(kinds)
    py_decref(names)
    return wrapper


def _object_new_accepts_excess(cls) -> bool:
    """Whether ``object.__new__(cls, ...)`` leaves the further arguments to
    an ``__init__`` of the class; else False with CPython's TypeError set."""
    current = _class_new_lookup(cls)
    inherited = _object_new_cached(global_load_ptr("py_object_root_cache"))
    same: int = ptr_eq(current, inherited)
    if same == 0 and _ptr_can_have_header(current) and ptr_is_null(inherited) == 0:
        inherited_func = pcc_gc_load_ptr(inherited, ptr_add(inherited, PYSTATICMETHODOBJECT_FUNC_OFFSET))
        current_func = current
        if load_i32(current, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STATICMETHOD:
            current_func = pcc_gc_load_ptr(current, ptr_add(current, PYSTATICMETHODOBJECT_FUNC_OFFSET))
        same = ptr_eq(current_func, inherited_func)
    py_decref(inherited)
    py_decref(current)
    if py_err_occurred() != 0:
        return False
    if same == 0:
        py_raise_owned(py_exc_new(3, cstr("object.__new__() takes exactly one argument (the type to instantiate)")))
        return False
    init = _class_attr_lookup_in_mro(cls, cstr("__init__"))
    if ptr_is_null(init) == 0:
        py_decref(init)
        return True
    if ptr_is_null(_class_lookup_in_mro(cls, cstr("__init__"))) == 0:
        return True
    parts = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(parts, 0, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
    store_ptr(parts, C_POINTER_SIZE, cstr("() takes no arguments"))
    _super_raise_message(3, parts, 2)
    return False


def _c_type_allocator(cls) -> c_ptr:
    """The builtin type that ``object.__new__(cls)`` allocates as: the builtin
    exception classes have no other ``__new__`` of their own."""
    owner = pcc_capi_exception_allocator(cls)
    if ptr_is_null(owner) != 0:
        return global_addr("PyBaseObject_Type")
    return owner


def _object_new_c_type(cls, args):
    """``object.__new__(cls, ...)`` for a class laid out by C code."""
    extra_args = py_tuple_get(args, 1)
    kwargs = py_tuple_get(args, 2)
    result = pcc_capi_new_checked(_c_type_allocator(cls), cls, extra_args, kwargs)
    py_decref(extra_args)
    py_decref(kwargs)
    return result


def _object_new_unsafe(cls) -> c_ptr:
    """``object.__new__(cls)`` of a class whose instances a builtin makes."""
    # The first class after every __new__ that is a Python function.
    other = cls
    index: int = 0
    while index < load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET) - 1:
        entry = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), index * C_POINTER_SIZE))
        index = index + 1
        if ((load_i32(entry, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0
                and _class_own_member(entry, cstr("__new__")) != 0):
            other = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), index * C_POINTER_SIZE))
    return _new_unsafe_error(global_load_ptr("py_object_root_cache"), cls, other)


@c_abi_export("py_object_new")
def py_object_new(cls) -> c_ptr:
    """``object.__new__(cls)`` with no other argument."""
    if _ptr_is_class(cls) and not _object_allocator_supports_class(cls):
        return _object_new_unsafe(cls)
    return py_instance_new(cls)


def _object_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    if py_tuple_len(args) != 3:
        py_raise_owned(py_exc_new(3, cstr("object.__new__() requires a class argument")))
        return null()
    cls = py_tuple_get(args, 0)
    extra_args = py_tuple_get(args, 1)
    kwargs = py_tuple_get(args, 2)
    has_excess: int = 0
    if py_tuple_len(extra_args) != 0 or py_dict_len(kwargs) != 0:
        has_excess = 1
    py_decref(extra_args)
    py_decref(kwargs)
    if not _ptr_is_class(cls) and pcc_capi_is_type_object_value(cls) != 0:
        result = _object_new_c_type(cls, args)
        py_decref(cls)
        return result
    if not _ptr_is_class(cls):
        shown = py_obj_type_name(cls)
        py_decref(cls)
        if ptr_is_null(shown) != 0:
            return null()
        parts = stack_alloc(3 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("object.__new__(X): X is not a type object ("))
        store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr(")"))
        _super_raise_message(3, parts, 3)
        py_decref(shown)
        return null()
    if not _object_allocator_supports_class(cls):
        _object_new_unsafe(cls)
        py_decref(cls)
        return null()
    if has_excess != 0:
        if not _object_new_accepts_excess(cls):
            py_decref(cls)
            return null()
    result = py_instance_new(cls)
    py_decref(cls)
    return _class_require_result(
        result, cstr("object.__new__"), cstr("object allocation failed without setting an exception")
    )


@c_abi_export("pcc_class_allocator_describe")
def _allocator_describe(function, root) -> int:
    """``type.__new__.__qualname__``, with the type's name first, and
    ``__self__``, the type. 0, or -1."""
    type_name = _builtin_type_name_part(root, 0)
    if ptr_is_null(type_name) != 0:
        return -1
    tail = py_str_new(cstr(".__new__"), 8)
    qualname = null()
    if ptr_is_null(tail) == 0:
        qualname = py_str_concat(type_name, tail)
        py_decref(tail)
    py_decref(type_name)
    if ptr_is_null(qualname) != 0:
        return -1
    status: int = py_obj_setattr(function, cstr("__qualname__"), qualname)
    py_decref(qualname)
    return pcc_function_set_self(function, root) if status == 0 else status


def _dict_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _container_new(PY_TYPE_DICT, args)


def _list_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _container_new(PY_TYPE_LIST, args)


def _set_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _container_new(PY_TYPE_SET, args)


def _property_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return pcc_descriptor_new(PY_TYPE_PROPERTY, args)


def _staticmethod_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return pcc_descriptor_new(PY_TYPE_STATICMETHOD, args)


def _classmethod_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return pcc_descriptor_new(PY_TYPE_CLASSMETHOD, args)


def _frozenset_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """``frozenset.__new__(cls, iterable=())``: the frozen set itself, or a
    new ``cls`` instance that holds it."""
    cls = py_tuple_get(args, 0)
    positional = py_tuple_get(args, 1)
    keywords = py_tuple_get(args, 2)
    result = null()
    if ptr_is_null(cls) == 0 and ptr_is_null(positional) == 0 and ptr_is_null(keywords) == 0:
        result = _frozenset_new(cls, positional, keywords)
    py_decref(keywords)
    py_decref(positional)
    py_decref(cls)
    return result


@c_abi_export("py_frozenset_subclass_new")
def py_frozenset_subclass_new(cls, args, kwargs) -> c_ptr:
    """``cls(*args, **kwargs)`` before ``__init__``, for a subclass of
    frozenset without a ``__new__`` of its own; ``args`` and ``kwargs`` may
    be NULL. NULL without an exception for any other class."""
    if _class_has_container_base(cls, _FROZENSET_CLASS_TAG) == 0:
        return null()
    positional = args
    if ptr_is_null(args) != 0:
        positional = py_tuple_new(0)
    result = _frozenset_new(cls, positional, global_load_ptr("py_None") if ptr_is_null(kwargs) != 0 else kwargs)
    if ptr_is_null(args) != 0:
        py_decref(positional)
    return result


def _frozenset_new(cls, positional, keywords) -> c_ptr:
    exact: int = 0
    if not _ptr_is_class(cls):
        return _new_receiver_error(cstr("frozenset"), cls, 0)
    if py_builtin_type_class_tag(cls) == _FROZENSET_CLASS_TAG:
        exact = 1
    elif _class_has_container_base(cls, _FROZENSET_CLASS_TAG) == 0:
        return _new_receiver_error(cstr("frozenset"), cls, 1)
    if (ptr_eq(keywords, global_load_ptr("py_None")) == 0 and py_dict_len(keywords) != 0
            and (exact != 0 or _object_overrides(cls, cstr("__init__")) == 0)):
        py_raise_owned(py_exc_new(3, cstr("frozenset() takes no keyword arguments")))
        return null()
    given: int = py_tuple_len(positional)
    if given > 1:
        message = stack_alloc(200)
        length: int = _type_new_message_append(message, 0, cstr("frozenset expected at most 1 argument, got "))
        number = stack_alloc(24)
        length = _type_new_message_append(message, length, _member_decimal(number, given))
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    if given == 0:
        value = py_frozenset_new()
    else:
        source = py_tuple_get(positional, 0)
        value = py_frozenset_from_iterable(source)
        py_decref(source)
    if ptr_is_null(value) != 0 or exact != 0:
        return value
    instance = py_instance_new(cls)
    if ptr_is_null(instance) == 0:
        pcc_gc_store_field_ptr(instance, _instance_builtin_payload_slot(instance, cls), value)
    py_decref(value)
    return instance


def _container_new(tag: int, args: c_ptr) -> c_ptr:
    """``dict.__new__(cls, ...)``, or list's or set's: an empty ``cls``; only
    __init__ reads the other arguments."""
    cls = py_tuple_get(args, 0)
    if ptr_is_null(cls) != 0:
        return null()
    result = null()
    if not _ptr_is_class(cls):
        _number_new_type_error(tag, cls, 0)
    elif py_builtin_type_class_tag(cls) == tag:
        if tag == PY_TYPE_DICT:
            result = py_dict_new()
        elif tag == PY_TYPE_LIST:
            result = py_list_new(0)
        else:
            result = py_set_new()
    else:
        inherits: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS
        if tag != PY_TYPE_DICT:
            inherits = _class_has_container_base(cls, tag)
        if inherits != 0:
            result = py_instance_new(cls)
        else:
            _number_new_type_error(tag, cls, 1)
    py_decref(cls)
    return result


@c_abi_export("pcc_class_is_builtin_exception")
def _is_builtin_exception_class(cls) -> int:
    """Whether ``cls`` is one of the interpreter's exception classes."""
    index: int = 0
    while index < 65:
        if ptr_eq(load_ptr(global_addr("py_exc_classes"), index * C_POINTER_SIZE), cls) != 0:
            return 1
        index = index + 1
    return 0


def _exception_other_new(cls, owner):
    """The class (borrowed) whose ``__new__`` must make a ``cls`` because
    ``owner``'s cannot, or NULL when it can. OSError and MemoryError have
    their own allocator, which the classes below them need: the answer is the
    first one in the MRO that has it from there, and no ``__new__`` of the
    program's."""
    special = py_exc_builtin_class(14)  # PY_EXC_OSERROR
    if _super_mro_index(cls, special) < 0:
        special = py_exc_builtin_class(19)  # PY_EXC_MEMORYERROR
        if _super_mro_index(cls, special) < 0:
            return null()
    if _super_mro_index(owner, special) >= 0:
        return null()
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        candidate = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if _super_mro_index(candidate, special) >= 0 and _object_overrides(candidate, cstr("__new__")) == 0:
            return candidate
        index = index + 1
    return special


def _exception_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """``E.__new__(cls, *args, **kwargs)`` of a builtin exception class E,
    which ``captures`` holds: a new ``cls`` that keeps ``args``. __init__
    reads the keywords."""
    owner = py_tuple_get(captures, 0)
    cls = py_tuple_get(args, 0)
    positional = py_tuple_get(args, 1)
    result = null()
    if ptr_is_null(owner) == 0 and ptr_is_null(cls) == 0 and ptr_is_null(positional) == 0:
        if not _ptr_is_class(cls):
            _new_receiver_error(load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET), cls, 0)
        elif _super_mro_index(cls, owner) < 0:
            _new_receiver_error(load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET), cls, 1)
        else:
            other = _exception_other_new(cls, owner)
            if ptr_is_null(other) == 0:
                _new_unsafe_error(owner, cls, other)
            elif _is_builtin_exception_class(cls) != 0 and py_exc_member_family(cls) >= 58:
                # A unicode error's __init__ checks the arguments.
                result = py_exc_new_with_class(cls, null())
                if ptr_is_null(result) == 0 and py_exc_set_args(result, positional) != 0:
                    py_decref(result)
                    result = null()
            elif _is_builtin_exception_class(cls) != 0:
                result = py_obj_call(cls, positional, null())
            else:
                result = py_instance_new(cls)
                if ptr_is_null(result) == 0:
                    result = py_exception_new_args(result, positional)
    py_decref(positional)
    py_decref(cls)
    py_decref(owner)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        _special_error(cstr("exception allocation failed without an exception"))
    return result


@c_abi_export("pcc_class_has_cached_new")
def _has_cached_new(owner) -> int:
    """Whether ``owner`` is a builtin class whose ``__new__`` is made when
    something first asks for it: object, type, str, dict, list, set, frozenset,
    property, staticmethod, classmethod and the exceptions."""
    if ptr_eq(owner, global_load_ptr("py_object_root_cache")) != 0:
        return 1
    tag: int = py_builtin_type_class_tag(owner)
    if tag == PY_TYPE_STR or tag == PY_TYPE_CLASS:
        return 1
    if tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_SET or tag == _FROZENSET_CLASS_TAG:
        return 1
    if tag == PY_TYPE_PROPERTY or tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD:
        return 1
    return _is_builtin_exception_class(owner)


def _object_new_cache_fill(root, result_slot) -> None:
    """Called with the owned cache mutex, without the GC graph lock."""
    attrs = py_class_attrs_dict(root, 1)
    if ptr_is_null(attrs) != 0:
        _class_require_result(null(), cstr("object.__new__"), cstr("object allocator namespace allocation failed"))
        return
    key = py_str_new(cstr("__new__"), 7)
    if ptr_is_null(key) == 0:
        descriptor = py_dict_get(attrs, key)
        if ptr_is_null(descriptor) != 0:
            exception: int = _is_builtin_exception_class(root)
            captures = _exception_new_captures(root) if exception != 0 else _object_new_captures()
            function = null()
            if ptr_is_null(captures) == 0 and py_err_occurred() == 0:
                tag: int = py_builtin_type_class_tag(root)
                if exception != 0:
                    function = py_func_new_bound(_exception_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_STR:
                    function = py_func_new_bound(_str_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_CLASS:
                    function = py_func_new_bound(_type_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_DICT:
                    function = py_func_new_bound(_dict_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_LIST:
                    function = py_func_new_bound(_list_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_SET:
                    function = py_func_new_bound(_set_new_entry, captures, cstr("__new__"), null())
                elif tag == _FROZENSET_CLASS_TAG:
                    function = py_func_new_bound(_frozenset_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_PROPERTY:
                    function = py_func_new_bound(_property_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_STATICMETHOD:
                    function = py_func_new_bound(_staticmethod_new_entry, captures, cstr("__new__"), null())
                elif tag == PY_TYPE_CLASSMETHOD:
                    function = py_func_new_bound(_classmethod_new_entry, captures, cstr("__new__"), null())
                else:
                    function = py_func_new_bound(_object_new_entry, captures, cstr("__new__"), null())
            py_decref(captures)
            if ptr_is_null(function) == 0:
                if py_err_occurred() == 0 and _allocator_describe(function, root) == 0:
                    descriptor = py_staticmethod_new(function)
                    if ptr_is_null(descriptor) == 0:
                        if py_err_occurred() == 0:
                            py_dict_set(attrs, key, descriptor)
                            # A namespace write: retire cached outcomes, as
                            # py_class_setattr_raw does.
                            _bump_class_attr_cache_epoch()
                            if py_err_occurred() == 0:
                                pcc_gc_store_root(result_slot, descriptor)
                        py_decref(descriptor)
                py_decref(function)
        else:
            pcc_gc_store_root(result_slot, descriptor)
            py_decref(descriptor)
        py_decref(key)
    if ptr_is_null(load_ptr(result_slot, 0)) != 0:
        _class_require_result(null(), cstr("object.__new__"), cstr("object allocator callable allocation failed"))


@c_abi_export("pcc_class_object_new_cached")
def _object_new_cached(root) -> c_ptr:
    slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(slot, 0, null())
    handle = pcc_gc_scheduler_root_register_handle(slot)
    if ptr_is_null(handle) != 0:
        return _class_require_result(null(), cstr("object.__new__"), cstr("object allocator result root registration failed"))
    mutex = _object_new_cache_mutex()
    if ptr_is_null(mutex) != 0 or pcc_mutex_lock(mutex) != 0:
        pcc_gc_scheduler_root_unregister_handle(handle)
        return _class_require_result(null(), cstr("object.__new__"), cstr("object allocator cache lock failed"))
    _object_new_cache_fill(root, slot)
    pcc_mutex_unlock(mutex)
    pcc_gc_scheduler_root_unregister_handle(handle)
    return pcc_gc_take_slot(slot)


def _class_new_return_value(value, key) -> c_ptr:
    # Key cleanup must finish before the raw return reference is handed off.
    slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(slot, 0, value)
    py_decref(key)
    return pcc_gc_take_slot(slot)


def _class_new_lookup(cls) -> c_ptr:
    """Resolve namespace and native method entries in the same C3 order."""
    root = global_load_ptr("py_object_root_cache")
    key = py_str_new(cstr("__new__"), 7)
    if ptr_is_null(key) != 0:
        return null()
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    i: int = 0
    while i < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, i * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            if ptr_eq(owner, root) != 0:
                py_decref(key)
                if not _object_allocator_supports_class(cls):
                    py_raise_owned(py_exc_new(11, cstr("owned __new__ lookup does not implement this builtin allocator")))
                    return null()
                return _object_new_cached(root)
            attrs = py_class_attrs_dict(owner, 0)
            if ptr_is_null(attrs) == 0:
                value = py_dict_get(attrs, key)
                if ptr_is_null(value) == 0:
                    return _class_new_return_value(value, key)
            n_methods: int = load_i32(owner, PYCLASSOBJECT_N_METHODS_OFFSET)
            methods = load_ptr(owner, PYCLASSOBJECT_METHODS_OFFSET)
            j: int = 0
            while j < n_methods:
                offset: int = j * PYCLASSMETHOD_SIZE
                method_name = load_ptr(methods, offset + PYCLASSMETHOD_NAME_OFFSET)
                if _strs_eq(method_name, cstr("__new__")) != 0:
                    value = load_ptr(methods, offset + PYCLASSMETHOD_FUNC_OFFSET)
                    if _ptr_can_have_header(value):
                        py_incref(value)
                        return _class_new_return_value(value, key)
                j = j + 1
            if _has_cached_new(owner) != 0:
                py_decref(key)
                return _object_new_cached(owner)
        i = i + 1
    py_decref(key)
    return null()


@c_abi_export("py_class_init_is_assigned")
def py_class_init_is_assigned(cls) -> int:
    """1 when the ``__init__`` of a program class is not a method that its
    class statement defines with ``def`` but another object, which has a say
    in how it binds: a staticmethod, a partialmethod, a C function."""
    name = cstr("__init__")
    owned: int = 0
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        key = py_str_new(name, 8)
        if ptr_is_null(key) != 0:
            return 0
        owned = 1
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    assigned: int = 0
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        index = index + 1
        if ptr_is_null(owner) != 0 or (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            break  # A builtin class: its own initializer follows.
        found = null()
        attrs = py_class_attrs_dict(owner, 0)
        if ptr_is_null(attrs) == 0:
            found = py_dict_get(attrs, key)
        method = _own_method(owner, name)
        if ptr_is_null(found) == 0:
            if _member_tag(found) != PY_TYPE_FUNC or ptr_is_null(method) != 0:
                assigned = 1
            py_decref(found)
            break
        if ptr_is_null(method) == 0:
            break
    if owned != 0:
        py_decref(key)
    return assigned


@c_abi_export("py_class_new_override")
def py_class_new_override(cls):
    """A NEW reference to the ``__new__`` that a program assigned to ``cls``
    or a base after the class body ran (``C.__new__ = staticmethod(f)``), or
    NULL: py_class_lookup answers with the function of the class body."""
    name = cstr("__new__")
    owned: int = 0
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        key = py_str_new(name, 7)
        if ptr_is_null(key) != 0:
            return null()
        owned = 1
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    found = null()
    method = null()
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        index = index + 1
        if ptr_is_null(owner) != 0 or (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            break  # A builtin class: its own allocator follows.
        attrs = py_class_attrs_dict(owner, 0)
        if ptr_is_null(attrs) == 0:
            found = py_dict_get(attrs, key)
        method = _own_method(owner, name)
        if ptr_is_null(found) == 0 or ptr_is_null(method) == 0:
            break
    if owned != 0:
        py_decref(key)
    if _member_tag(found) == PY_TYPE_STATICMETHOD:
        function = pcc_gc_load_ptr(found, ptr_add(found, PYSTATICMETHODOBJECT_FUNC_OFFSET))
        py_incref(function)
        py_decref(found)
        found = function
    if ptr_is_null(found) == 0 and ptr_eq(found, method) != 0:
        py_decref(found)
        return null()
    return found


def _metaclass_call_body(slots, owned):
    # The namespace owns descriptors; the native method table can also
    # contain a raw entry point. Preserve that distinction while binding.
    meta = load_ptr(slots, 4 * C_POINTER_SIZE)
    descriptor = _class_attr_lookup_in_mro(meta, cstr("__call__"))
    borrowed: int = 0
    if ptr_is_null(descriptor) != 0:
        if py_err_occurred() != 0:
            return null()
        descriptor = py_class_lookup(load_ptr(slots, 4 * C_POINTER_SIZE), cstr("__call__"))
        borrowed = 1
    if ptr_is_null(descriptor) != 0:
        # No override, including inherited default type.__call__. The caller
        # performs ordinary type construction instead of calling itself.
        return null()
    _instance_lookup_hold(slots, owned, 5, descriptor, borrowed)
    descriptor = load_ptr(slots, 5 * C_POINTER_SIZE)
    cls = load_ptr(slots, C_POINTER_SIZE)
    meta = load_ptr(slots, 4 * C_POINTER_SIZE)
    if not _ptr_can_have_header(descriptor):
        # py_instance_bind_method's owned wrapper already supports native
        # entries. Never read a PyObject header from an unmanaged code address.
        bound = py_instance_bind_method(descriptor, cls, cstr("__call__"))
    else:
        tag: int = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if tag == PY_TYPE_FUNC and _function_binds_instance(descriptor) != 0:
            bound = py_instance_bind_method(descriptor, cls, cstr("__call__"))
        elif tag == PY_TYPE_CLASSMETHOD:
            # A classmethod descriptor belongs to the metaclass, so bind its
            # owner once; do not also prepend the class being constructed.
            bound = _classmethod_bind(descriptor, meta)
        else:
            bound = _descriptor_call_get(descriptor, cls, meta)
            if ptr_is_null(bound) != 0:
                if py_err_occurred() != 0:
                    return null()
                bound = load_ptr(slots, 5 * C_POINTER_SIZE)
                py_incref(bound)
    if ptr_is_null(bound) != 0:
        return _class_require_result(null(), cstr("metaclass __call__ binding"),
                                     cstr("metaclass __call__ binding returned NULL without an exception"))
    _instance_lookup_hold(slots, owned, 6, bound, 0)
    result = py_obj_call(load_ptr(slots, 6 * C_POINTER_SIZE),
                         load_ptr(slots, 2 * C_POINTER_SIZE),
                         load_ptr(slots, 3 * C_POINTER_SIZE))
    return _class_require_result(result, cstr("metaclass __call__"),
                                 cstr("metaclass __call__ returned NULL without an exception"))


@c_abi_export("py_class_metaclass_call")
def py_class_metaclass_call(cls, args, kwargs):
    """One owned override result; NULL/no-error means ordinary construction.

    Special-method lookup uses the actual class's metaclass, never the class
    or instance namespace. Descriptor failures and failed callbacks preserve
    their exception and must not select the default construction path.
    """
    meta = _metaclass(cls)
    if ptr_is_null(meta) != 0:
        return null()
    if py_builtin_type_class_tag(meta) == PY_TYPE_CLASS:
        return null()
    # Reuse the eight-slot lookup lease protocol, including raw-method
    # classification, aliasing and exception retirement.
    # result, cls, args, kwargs, metaclass, descriptor, bound callable, error.
    slots = stack_alloc(8 * C_POINTER_SIZE)
    owned = stack_alloc(8 * C_POINTER_SIZE)
    handles = stack_alloc(8 * C_POINTER_SIZE)
    memset(slots, 0, 8 * C_POINTER_SIZE)
    memset(owned, 0, 8 * C_POINTER_SIZE)
    memset(handles, 0, 8 * C_POINTER_SIZE)
    _instance_lookup_hold(slots, owned, 1, cls, 1)
    _instance_lookup_hold(slots, owned, 2, args, 1)
    _instance_lookup_hold(slots, owned, 3, kwargs, 1)
    _instance_lookup_hold(slots, owned, 4, meta, 1)
    count: int = 0
    while count < 8:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, count * C_POINTER_SIZE))
        if ptr_is_null(handle) != 0:
            break
        store_ptr(handles, count * C_POINTER_SIZE, handle)
        count = count + 1
    if count == 8:
        result = _metaclass_call_body(slots, owned)
        _instance_lookup_hold(slots, owned, 0, result, 0)
    else:
        _class_require_result(null(), cstr("metaclass __call__"),
                              cstr("metaclass temporary root registration failed"))
    saved_error_index: int = 7
    saved_error_offset: int = saved_error_index * C_POINTER_SIZE
    if py_err_occurred() != 0:
        _instance_lookup_hold(slots, owned, saved_error_index, py_current_exception(), 1)
    index: int = 6
    while index > 0:
        _instance_lookup_release(slots, owned, index)
        index = index - 1
    if ptr_is_null(load_ptr(slots, saved_error_offset)) == 0:
        py_raise(load_ptr(slots, saved_error_offset))
        _instance_lookup_release(slots, owned, saved_error_index)
    index = 0
    while index < count:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, index * C_POINTER_SIZE))
        index = index + 1
    return pcc_gc_take_slot(slots)


@c_abi_export("pcc_class_bases_tuple")
def _class_bases_tuple(cls):
    """NEW tuple: ``cls.__bases__``, ``(object,)`` for a class without bases
    and empty for object itself."""
    n_bases: int = load_i32(cls, PYCLASSOBJECT_N_BASES_OFFSET)
    bases = load_ptr(cls, PYCLASSOBJECT_BASES_OFFSET)
    if ptr_eq(cls, global_load_ptr("py_object_root_cache")) != 0:
        return py_tuple_new(0)
    if n_bases <= 0 or ptr_is_null(bases) != 0:
        result = py_tuple_new(1)
        if ptr_is_null(result) == 0:
            py_tuple_set_item(result, 0, py_subs_object_root())
        return result
    result = py_tuple_new(n_bases)
    if ptr_is_null(result) != 0:
        return result
    index: int = 0
    while index < n_bases:
        py_tuple_set_item(result, index, pcc_gc_load_ptr(cls, ptr_add(bases, index * C_POINTER_SIZE)))
        index = index + 1
    return result


@c_abi_export("pcc_class_qualname")
def _class_qualname(cls):
    """NEW str ``cls.__qualname__``: what the class statement or an assignment
    gave the class, else its name."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) == 0:
        key = py_str_new(cstr("__qualname__"), 12)
        if ptr_is_null(key) != 0:
            return null()
        found = py_dict_get(attrs, key)
        py_decref(key)
        if ptr_is_null(found) == 0 or py_err_occurred() != 0:
            return found
    return py_class_lookup(cls, cstr("__name__"))


@c_abi_export("py_class_getattr")
def py_class_getattr(cls, name):
    """``cls.name``, NEW; NULL without an exception when nothing answers. The
    metaclass's ``__getattr__`` is asked last."""
    if not _ptr_is_class(cls) or ptr_is_null(name) != 0:
        return null()
    epoch: int = _class_attr_cache_epoch()
    held = stack_alloc(8)
    store_i64(held, 0, 0)
    found = _class_getattr_found(cls, name, held)
    if ptr_is_null(found) == 0:
        if load_i64(held, 0) != 0:
            _attr_res_store(ptr_add(cls, _CLASS_OBJECT_KEY), name, _ATTR_RES_CLASS_READ, ptr_to_int(found), epoch)
        return found
    metaclass = _metaclass(cls)
    if ptr_is_null(metaclass) != 0:
        if py_err_occurred() == 0:
            _attr_res_store(ptr_add(cls, _CLASS_OBJECT_KEY), name, _ATTR_RES_ABSENT, 0, epoch)
        return null()
    if py_err_occurred() != 0:
        # An AttributeError that a descriptor raised asks the method too.
        if (ptr_is_null(_class_lookup_in_mro(metaclass, cstr("__getattr__"))) != 0
                or py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0):
            return null()
        py_clear_exception()
    hook = _class_attr_lookup_in_mro(metaclass, cstr("__getattr__"))
    if ptr_is_null(hook) != 0:
        return null()
    result = null()
    bound = py_instance_bind_method(hook, cls, cstr("__getattr__"))
    arguments = py_tuple_new(1)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(bound) == 0 and ptr_is_null(arguments) == 0 and ptr_is_null(key) == 0:
        py_tuple_set_item(arguments, 0, key)
        result = py_obj_call(bound, arguments, null())
    py_decref(key)
    py_decref(arguments)
    py_decref(bound)
    py_decref(hook)
    return result


def _builtin_text_part(name) -> int:
    """1 for ``__text_signature__``, 2 for ``__doc__`` and 0 for any other name."""
    if _strs_eq(name, cstr("__doc__")) != 0:
        return 2
    return 1 if _strs_eq(name, cstr("__text_signature__")) != 0 else 0


def _builtin_class_text(cls, part: int):
    """NEW signature (``part`` 1) or docstring (2) of a class of the runtime;
    NULL without an exception when CPython has no such builtin class or text."""
    return pcc_builtin_doc(cstr(""), load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), part)


def _class_getattr_found(cls, name, held):
    """``cls.name`` without the metaclass's ``__getattr__``. ``held`` gets 1
    when the value is what a class of the MRO holds, as it is: each read gives
    that value until the classes change."""
    if _cstr_is_dunder_dict(name) != 0:
        return _class_vars_proxy(cls)
    metaclass = _metaclass(cls)
    meta_attr = null()
    if ptr_is_null(metaclass) == 0:
        meta_attr = _class_attr_lookup_in_mro(metaclass, name)
        if ptr_is_null(meta_attr) == 0:
            if _descriptor_is_data(meta_attr):
                out = _descriptor_call_get(meta_attr, cls, metaclass)
                py_decref(meta_attr)
                if ptr_is_null(out) == 0 or py_err_occurred() != 0:
                    return out
            else:
                py_decref(meta_attr)
    # type.__bases__, type.__name__ and type.__qualname__ are data descriptors
    # of the metaclass, so a class namespace entry does not shadow them.
    if _strs_eq(name, cstr("__bases__")) != 0:
        return _class_bases_tuple(cls)
    if _cstr_is_dunder_name(name) != 0:
        return py_class_lookup(cls, name)
    if _strs_eq(name, cstr("__qualname__")) != 0:
        return _class_qualname(cls)
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        if _strs_eq(name, cstr("__annotations__")) != 0:
            return py_class_annotations(cls)
        if _strs_eq(name, cstr("__annotate__")) != 0:
            return py_class_annotate(cls)
    if load_i8(name, 0) == 95 and load_i8(name, 1) == 95:
        if _strs_eq(name, cstr("__type_params__")) != 0:
            return py_class_type_params(cls)
        if _strs_eq(name, cstr("__flags__")) != 0:
            return py_int_from_i64(py_class_type_flags(cls))
    kept: int = 0
    if _strs_eq(name, cstr("__new__")) != 0:
        value = _class_new_lookup(cls)
    else:
        kept = 1
        if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            part: int = _builtin_text_part(name)
            if part != 0:
                value = _builtin_class_text(cls, part)
                if ptr_is_null(value) == 0 or py_err_occurred() != 0:
                    return value
                if part == 1:
                    # Not the member of the class's instances.
                    value = global_load_ptr("py_None")
                    py_incref(value)
                    return value
        value = _class_attr_lookup_in_mro(cls, name)
    if py_err_occurred() != 0:
        return null()
    if _member_tag(value) == PY_TYPE_PROPERTY:
        # A built-in type can define an instance member named __module__.
        # Reading the type still returns the module of the type itself.
        if ((load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0
                and _strs_eq(name, cstr("__module__")) != 0):
            py_decref(value)
            return _builtin_type_name_part(cls, 1)
        # An int's real is a property for its instances, and a descriptor
        # for what reads the class.
        shown = pcc_class_slot_member(cls, name)
        if ptr_is_null(shown) == 0 or py_err_occurred() != 0:
            py_decref(value)
            return shown
    if ptr_is_null(value) == 0:
        bound = _classmethod_bind(value, cls)
        if ptr_eq(bound, value) == 0:
            py_decref(value)
            return bound
        descriptor_value = _descriptor_call_get(value, global_load_ptr("py_None"), cls)
        if ptr_is_null(descriptor_value) == 0 or py_err_occurred() != 0:
            py_decref(value)
            return descriptor_value
        store_i64(held, 0, kept)
        return bound
    value = pcc_class_slot_member(cls, name)
    if ptr_is_null(value) == 0 or py_err_occurred() != 0:
        return value
    method = py_class_lookup(cls, name)
    if ptr_is_null(method) == 0:
        # __name__ and __mro__ are made for each reading; the others belong
        # to the class.
        if _cstr_is_dunder_name(name) == 0 and _cstr_is_dunder_mro(name) == 0:
            if not _ptr_can_have_header(method):
                return null()
            py_incref(method)
            store_i64(held, 0, 1)
        return method
    if py_err_occurred() == 0 and py_class_derives_type(cls) != 0:
        # type's own methods come before object's: type.__init__.
        own_member = _type_namespace_get(name)
        if ptr_is_null(own_member) == 0:
            return own_member
    if py_err_occurred() == 0:
        builtin_member = _builtin_mro_member(cls, name, 1)
        if ptr_is_null(builtin_member) == 0:
            if _member_tag(builtin_member) == PY_TYPE_FUNC:
                # list.append: a builtin type's namespace does not change.
                store_i64(held, 0, 1)
            return _object_member_value(builtin_member, null(), cls, name)
    if py_err_occurred() == 0 and _object_member_name(name) != 0 and _mro_builtin_defines(cls, name) == 0:
        member = _object_namespace_get(name)
        if ptr_is_null(member) == 0:
            return _object_member_value(member, null(), cls, name)
    if py_err_occurred() == 0 and ptr_is_null(metaclass) == 0:
        # After every class of the MRO, object among them (type_getattro).
        meta_attr = _class_attr_lookup_in_mro(metaclass, name)
        if ptr_is_null(meta_attr) == 0:
            if (is_tagged_int(meta_attr) == 0
                    and load_i32(meta_attr, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC
                    and _function_binds_instance(meta_attr) != 0):
                # A class is an instance of its metaclass, whose functions
                # bind to it as a class's do to an instance.
                out = py_instance_bind_method(meta_attr, cls, name)
                py_decref(meta_attr)
                return out
            out = _descriptor_call_get(meta_attr, cls, metaclass)
            if ptr_is_null(out) == 0 or py_err_occurred() != 0:
                py_decref(meta_attr)
                return out
            return meta_attr
    if py_err_occurred() == 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        # type.__module__ of a builtin type, whose namespace does not hold it
        # (CPython keeps none in int.__dict__).
        if _strs_eq(name, cstr("__module__")) != 0:
            return _builtin_type_name_part(cls, 1)
    if py_err_occurred() == 0 and (_type_method_name(name) != 0 or _strs_eq(name, cstr("__call__")) != 0):
        # Any other class binds them (its metaclass is type), as no class or
        # metaclass before type defines them.
        type_member = _type_namespace_get(name)
        if ptr_is_null(type_member) == 0:
            type_bound = py_instance_bind_method(type_member, cls, name)
            py_decref(type_member)
            return type_bound
    if py_err_occurred() == 0 and _strs_eq(name, cstr("__text_signature__")) != 0:
        none_obj = global_load_ptr("py_None")
        py_incref(none_obj)
        return none_obj
    return null()


@c_abi_export("py_class_setattr_raw")
def py_class_setattr_raw(cls, name, value) -> int:
    if not _ptr_is_class(cls):
        return -1
    if ptr_is_null(name) != 0 or ptr_is_null(value) != 0:
        return -1
    cls = cls
    if _strs_eq(name, cstr("__del__")) != 0:
        _note_class_defines_del()
    displaced = stack_alloc(C_POINTER_SIZE)
    stored: int = _class_attr_exchange(cls, name, value, displaced, 0)
    _class_attr_drop_displaced(load_ptr(displaced, 0))
    return stored


def _class_attr_bind(cls, name, value) -> int:
    """py_class_setattr_raw, with the method table following the namespace
    before the displaced attribute is released."""
    if not _ptr_is_class(cls) or ptr_is_null(name) != 0 or ptr_is_null(value) != 0:
        return -1
    if _strs_eq(name, cstr("__del__")) != 0:
        _note_class_defines_del()
    displaced = stack_alloc(C_POINTER_SIZE)
    stored: int = _class_attr_exchange(cls, name, value, displaced, 1)
    if stored > 0:
        _class_method_alias_sync(cls, name, value)
        stored = 0
    _class_attr_drop_displaced(load_ptr(displaced, 0))
    return stored


@c_abi_export("pcc_class_method_alias_index")
def _class_method_alias_index(cls, name) -> int:
    """Index of ``name`` in ``cls``'s own method table, or -1."""
    signature = stack_alloc(8)
    _method_name_signature(name, signature)
    name_hash: int = load_i32(signature, 0) & 0xFFFFFFFF
    name_length: int = load_i32(signature, 4)
    count: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    methods = load_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET)
    found: int = -1
    index: int = 0
    while found < 0 and index < count:
        offset: int = index * PYCLASSMETHOD_SIZE
        if (load_i32(methods, offset + PYCLASSMETHOD_NAME_LENGTH_OFFSET) == name_length
                and (load_i32(methods, offset + PYCLASSMETHOD_NAME_HASH_OFFSET) & 0xFFFFFFFF) == name_hash
                and _strs_eq(load_ptr(methods, offset + PYCLASSMETHOD_NAME_OFFSET), name) != 0):
            found = index
        index = index + 1
    return found


def _class_method_alias_follow_locked(cls, name, value) -> int:
    """Make the entry of ``name`` in ``cls``'s method table follow ``value``,
    which its namespace now has (NULL: nothing). 1 when ``value`` needs an
    entry and there is none. The caller holds the graph lock, so that the
    lookups under that lock find no half-moved entry."""
    function: int = 0
    if (ptr_is_null(value) == 0 and is_tagged_int(value) == 0 and _ptr_can_have_header(value)
            and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC):
        function = 1
    elif ptr_eq(value, global_load_ptr("py_None")) != 0 and _strs_eq(name, cstr("__hash__")) != 0:
        # py_user_hash_dispatch finds an unhashable class by this alias.
        function = 1
    index: int = _class_method_alias_index(cls, name)
    if index >= 0:
        methods = load_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET)
        offset: int = index * PYCLASSMETHOD_SIZE
        if function != 0:
            store_ptr(methods, offset + PYCLASSMETHOD_FUNC_OFFSET, value)
            _class_note_borrowed_metadata_slot_store(cls, ptr_add(methods, offset + PYCLASSMETHOD_FUNC_OFFSET), value)
        else:
            count: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
            tail: int = (count - index - 1) * PYCLASSMETHOD_SIZE
            if tail > 0:
                memmove(ptr_add(methods, offset), ptr_add(methods, offset + PYCLASSMETHOD_SIZE), tail)
            # The vacated last entry stays inside the registered payload span.
            memset(ptr_add(methods, (count - 1) * PYCLASSMETHOD_SIZE), 0, PYCLASSMETHOD_SIZE)
            store_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET, count - 1)
        if _strs_eq(name, cstr("__del__")) != 0:
            del_method = null()
            if function != 0:
                del_method = value
            store_ptr(cls, PYCLASSOBJECT_DEL_METHOD_OFFSET, del_method)
            _class_note_borrowed_metadata_slot_store(cls, ptr_add(cls, PYCLASSOBJECT_DEL_METHOD_OFFSET), del_method)
        _bump_class_attr_cache_epoch()
        return 0
    return function


@c_abi_export("pcc_class_method_alias_sync")
def _class_method_alias_sync(cls, name, value) -> None:
    """Make ``cls``'s method-table alias of ``name`` follow its namespace
    entry, which the caller made ``value``.

    CPython's type lookup reads only the class ``__dict__``; pcc's method
    tables are borrowed aliases its MRO walks read first (construction,
    dunder dispatch, method calls). After ``Cls.name = value`` (``value`` a
    function) the alias is that function; after deletion or a non-function
    value there is none. A newly assigned function gains an alias under a
    copied name, since table names must outlive the class.

    Another thread can have written the name since, and then releases
    ``value``. The table follows the namespace as it is now, so its entry
    always is an attribute that the namespace keeps.
    """
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return
    pcc_py_gc_minor_graph_lock()
    attrs = py_class_attrs_dict(cls, 0)
    current = null()
    if ptr_is_null(attrs) == 0:
        current = py_dict_get(attrs, key)
    if ptr_eq(current, value) != 0:
        if _class_method_alias_follow_locked(cls, name, value) != 0:
            size: int = strlen(name) + 1
            stable = malloc(size)
            if ptr_is_null(stable) == 0:
                memcpy(stable, name, size)
                py_class_add_method(cls, stable, value)
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(current) == 0:
        py_decref(current)
    py_decref(key)


@c_abi_export("py_class_bind_body_attr")
def py_class_bind_body_attr(cls, name, value) -> int:
    """An assignment in a class body: ``name = value`` binds a function as a
    method, like ``def name`` does."""
    return _class_attr_bind(cls, name, value)


@c_abi_export("pcc_class_is_immutable")
def _class_is_immutable(cls) -> int:
    """1 for a class CPython builds in C, whose attributes no program changes.

    abc.ABC and abc.ABCMeta live as long as those but are Python classes."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return 0
    address: int = ptr_to_int(cls)
    if (atomic_load_i64(global_addr("pcc_abc_metaclass_bits"), 0, "acquire") == address
            or atomic_load_i64(global_addr("pcc_abc_class_bits"), 0, "acquire") == address):
        return 0
    return 1


def _class_store_refused(cls, name, delete: int) -> int:
    """1, with TypeError set, when type refuses to bind ``name`` in ``cls`` or
    to delete it whatever the value is; 0 otherwise."""
    parts = stack_alloc(5 * C_POINTER_SIZE)
    if _class_is_immutable(cls) != 0:
        store_ptr(parts, 0, cstr("cannot set '"))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' attribute of immutable type '"))
    elif load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return 0
    elif _names_contain(cstr(" __base__ __basicsize__ __dictoffset__ __flags__ __itemsize__ __weakrefoffset__ "), name) != 0:
        py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
        return 1
    elif _names_contain(cstr(" __dict__ __mro__ __text_signature__ "), name) != 0:
        store_ptr(parts, 0, cstr("attribute '"))
        store_ptr(parts, C_POINTER_SIZE, name)
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' of 'type' objects is not writable"))
        _super_raise_message(6, parts, 3)
        return 1
    elif delete != 0 and _names_contain(
            cstr(" __bases__ __doc__ __module__ __name__ __qualname__ __type_params__ "), name) != 0:
        store_ptr(parts, 0, cstr("cannot delete '"))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' attribute of type '"))
    else:
        return 0
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 3 * C_POINTER_SIZE, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr("'"))
    _super_raise_message(3, parts, 5)
    return 1


def _class_set_own_name(cls, name, value) -> int:
    """Set type.__name__ or type.__qualname__ of ``cls``: 0, or -1 with an
    exception."""
    text = py_str_payload(value)
    if ptr_is_null(text) != 0:
        shown = py_obj_type_name(value)
        parts = stack_alloc(7 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("can only assign string to "))
        store_ptr(parts, C_POINTER_SIZE, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("."))
        store_ptr(parts, 3 * C_POINTER_SIZE, name)
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr(", not '"))
        store_ptr(parts, 5 * C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 6 * C_POINTER_SIZE, cstr("'"))
        _super_raise_message(3, parts, 7)
        py_decref(shown)
        return -1
    if _cstr_is_dunder_name(name) == 0:
        return _class_attr_bind(cls, name, value)
    size: int = load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET)
    if strlen(py_str_utf8(text)) != size:
        py_raise_owned(py_exc_new(2, cstr("type name must not contain null characters")))
        return -1
    # The qualified name stays what it was, also where it was the name.
    qualname = _class_qualname(cls)
    if ptr_is_null(qualname) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, cstr("__qualname__"), qualname)
    py_decref(qualname)
    own_name = malloc(size + 1)
    if status != 0 or ptr_is_null(own_name) != 0:
        return -1
    memcpy(own_name, py_str_utf8(text), size + 1)
    # Another thread may be reading the previous name, so it is not freed.
    store_ptr(cls, PYCLASSOBJECT_NAME_OFFSET, own_name)
    _bump_class_attr_cache_epoch()
    return 0


@c_abi_export("py_class_setattr")
def py_class_setattr(cls, name, value) -> int:
    if not _ptr_is_class(cls):
        return -1
    if ptr_is_null(name) != 0 or ptr_is_null(value) != 0:
        return -1
    cls = cls
    metaclass = _metaclass(cls)
    if ptr_is_null(metaclass) == 0:
        meta_attr = _class_attr_lookup_in_mro(metaclass, name)
        if ptr_is_null(meta_attr) == 0:
            if _descriptor_is_data(meta_attr):
                rc: int = _descriptor_call_set(meta_attr, cls, value)
                py_decref(meta_attr)
                return rc
            py_decref(meta_attr)
    if _class_store_refused(cls, name, 0) != 0 or pcc_class_slot_kept(cls, name) != 0:
        return -1
    if _cstr_is_dunder_name(name) != 0 or _strs_eq(name, cstr("__qualname__")) != 0:
        return _class_set_own_name(cls, name, value)
    if _strs_eq(name, cstr("__bases__")) != 0:
        return pcc_class_set_bases(cls, value)
    if _strs_eq(name, cstr("__annotations__")) != 0:
        return py_class_annotations_store(cls, 0, value)
    if _strs_eq(name, cstr("__annotate__")) != 0:
        return py_class_annotations_store(cls, 1, value)
    # ``type.__abstractmethods__``'s setter also decides whether
    # object.__new__ refuses the class.
    abstract: int = -1
    if _strs_eq(name, cstr("__abstractmethods__")) != 0:
        abstract = py_obj_truthy(value)
        if py_err_occurred() != 0:
            return -1
    stored: int = _class_attr_bind(cls, name, value)
    if stored == 0 and abstract >= 0:
        _abc_set_abstract_flag(cls, abstract)
    return stored


@c_abi_export("py_class_delattr")
def py_class_delattr(cls, name) -> int:
    if not _ptr_is_class(cls) or ptr_is_null(name) != 0:
        return -1
    cls = cls
    metaclass = _metaclass(cls)
    if ptr_is_null(metaclass) == 0:
        meta_attr = _class_attr_lookup_in_mro(metaclass, name)
        if ptr_is_null(meta_attr) == 0:
            if _descriptor_is_data(meta_attr):
                rc: int = _descriptor_call_delete(meta_attr, cls)
                py_decref(meta_attr)
                return rc
            py_decref(meta_attr)
    if _class_store_refused(cls, name, 1) != 0 or pcc_class_slot_kept(cls, name) != 0:
        return -1
    annotate: int = _strs_eq(name, cstr("__annotate__"))
    if annotate != 0 or _strs_eq(name, cstr("__annotations__")) != 0:
        name = py_class_annotations_key(cls, annotate)
        if ptr_is_null(name) != 0:
            return -1
    displaced = stack_alloc(C_POINTER_SIZE)
    rc: int = _class_attr_exchange(cls, name, null(), displaced, 1)
    if rc == 0 and _strs_eq(name, cstr("__abstractmethods__")) != 0:
        _abc_set_abstract_flag(cls, 0)
    _class_attr_drop_displaced(load_ptr(displaced, 0))
    return rc


@c_abi_export("py_class_attrs_dispose")
def py_class_attrs_dispose(cls) -> None:
    if ptr_is_null(cls) != 0:
        return
    attrs = load_ptr(cls, PYCLASSOBJECT_ATTRS_OFFSET)
    if ptr_is_null(attrs) == 0:
        store_ptr(cls, PYCLASSOBJECT_ATTRS_OFFSET, null())
        py_decref(attrs)


@c_abi_export("py_class_attrs_retarget")
def py_class_attrs_retarget(source, destination) -> int:
    if not _ptr_is_class(source) or not _ptr_is_class(destination):
        return -1
    attrs = pcc_gc_load_ptr(source, ptr_add(source, PYCLASSOBJECT_ATTRS_OFFSET))
    if ptr_is_null(attrs) != 0:
        return 0
    existing = pcc_gc_load_ptr(destination, ptr_add(destination, PYCLASSOBJECT_ATTRS_OFFSET))
    if ptr_is_null(existing) == 0:
        return -1
    py_dict_mark_class_namespace(attrs)
    pcc_gc_store_ptr(destination, ptr_add(destination, PYCLASSOBJECT_ATTRS_OFFSET), attrs)
    return 0


def _exception_keeps_layout(cls) -> int:
    """Whether a builtin exception class adds no member to those of its base,
    as ValueError and OSError's subclasses do."""
    if _class_has_exception_base(cls) == 0:
        return 0
    base = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), C_POINTER_SIZE))
    return 1 if _class_has_exception_base(base) != 0 and py_exc_layout_count(cls) == py_exc_layout_count(base) else 0


@c_abi_export("pcc_class_solid_base")
def _class_solid_base(cls):
    """The class of ``cls``'s MRO that its instance layout comes from: the
    first builtin type with a layout of its own, or a class with non-empty
    ``__slots__`` (CPython's solid_base)."""
    root = global_load_ptr("py_object_root_cache")
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(m, root) == 0 and _class_is_immutable(m) != 0 and _exception_keeps_layout(m) == 0:
            return m
        if (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
            if load_i32(m, PYCLASSOBJECT_N_FIELDS_OFFSET) > 0:
                return m
        index = index + 1
    return root


@c_abi_export("pcc_class_best_base")
def _class_best_base(cls):
    """``cls.__base__``, borrowed: the base with the most derived layout, the
    first of them; None for object itself."""
    n_bases: int = load_i32(cls, PYCLASSOBJECT_N_BASES_OFFSET)
    bases = load_ptr(cls, PYCLASSOBJECT_BASES_OFFSET)
    if n_bases <= 0 or ptr_is_null(bases) != 0:
        if ptr_eq(cls, global_load_ptr("py_object_root_cache")) != 0:
            return global_load_ptr("py_None")
        return py_subs_object_root()
    best = pcc_gc_load_ptr(cls, bases)
    if n_bases == 1:
        return best
    winner = _class_solid_base(best)
    index: int = 1
    while index < n_bases:
        base = pcc_gc_load_ptr(cls, ptr_add(bases, index * C_POINTER_SIZE))
        solid = _class_solid_base(base)
        if ptr_eq(solid, winner) == 0 and _class_mro_holds(solid, winner) != 0:
            winner = solid
            best = base
        index = index + 1
    return best


@c_abi_export("py_class_lookup")
def py_class_lookup(cls, name):
    if not _ptr_is_class(cls):
        return null()
    if ptr_is_null(name) != 0:
        return null()
    cls = cls
    if _cstr_is_dunder_name(name) != 0:
        cls_name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        if ptr_is_null(cls_name) != 0:
            return py_str_new(name, 0)
        if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            # A builtin type's name is its tp_name: __name__ is the part
            # after the last dot ("re.Match" is Match).
            return _builtin_type_name_part(cls, 0)
        return py_str_new(cls_name, strlen(cls_name))
    if _cstr_is_dunder_mro(name) != 0:
        n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
        mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
        t = py_tuple_new(n_mro)
        i: int = 0
        while i < n_mro:
            item = pcc_gc_load_ptr(cls, ptr_add(mro, i * 8))
            py_tuple_set_item(t, i, item)
            i = i + 1
        return t
    if _strs_eq(name, cstr("__base__")) != 0:
        return _class_best_base(cls)
    return _class_lookup_in_mro(cls, name)


@c_abi_export("py_class_add_method")
def py_class_add_method(cls, name, func) -> None:
    # ABI contract mirrors py_internal.h: name is immutable/lifetime-borrowed,
    # and callers serialize mutation of this realloc-backed method table.
    if not _ptr_is_class(cls):
        return
    if ptr_is_null(name) != 0:
        return
    signature = stack_alloc(8)
    _method_name_signature(name, signature)
    name_hash: int = load_i32(signature, 0) & 0xFFFFFFFF
    name_length: int = load_i32(signature, 4)
    cls = cls
    # The lookups under the graph lock read the table that realloc can move.
    pcc_py_gc_minor_graph_lock()
    n_methods_i32: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    new_n: int = n_methods_i32 + 1
    methods = load_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET)
    new_methods = realloc(methods, new_n * PYCLASSMETHOD_SIZE)
    if ptr_is_null(new_methods) != 0:
        pcc_py_gc_minor_graph_unlock()
        return
    method_off: int = n_methods_i32 * PYCLASSMETHOD_SIZE
    store_ptr(new_methods, method_off + PYCLASSMETHOD_NAME_OFFSET, name)
    store_ptr(new_methods, method_off + PYCLASSMETHOD_FUNC_OFFSET, func)
    store_i32(new_methods, method_off + PYCLASSMETHOD_NAME_HASH_OFFSET, name_hash)
    store_i32(new_methods, method_off + PYCLASSMETHOD_NAME_LENGTH_OFFSET, name_length)
    store_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET, new_methods)
    store_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET, new_n)
    _class_note_borrowed_metadata_slot_store(
        cls,
        ptr_add(new_methods, method_off + 8),
        func,
    )
    if _strs_eq(name, cstr("__del__")) != 0:
        # Borrowed update-only alias for GC forwarding.  py_user_del_dispatch
        # deliberately resolves through py_class_lookup rather than treating
        # this slot as a separate semantic cache.
        _note_class_defines_del()
        store_ptr(cls, PYCLASSOBJECT_DEL_METHOD_OFFSET, func)
        _class_note_borrowed_metadata_slot_store(cls, ptr_add(cls, PYCLASSOBJECT_DEL_METHOD_OFFSET), func)
    # The table holds functions, None and raw native entries. None of them is a
    # data descriptor, and a raw entry has no object header to ask.
    _note_class_store_hook(cls, name, 0)
    # A newly installed data descriptor can shadow an already-cached instance
    # field. Release-publish only after the whole method-table/GC metadata
    # transaction is complete, matching the C oracle.
    _bump_class_attr_cache_epoch()
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("py_class_set_metaclass")
def py_class_set_metaclass(cls, metaclass) -> None:
    if not _ptr_is_class(cls):
        return
    cls = cls
    if ptr_is_null(metaclass) == 0:
        if not _ptr_is_class(metaclass):
            return
        metaclass = metaclass
    if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(cls, PYCLASSOBJECT_METACLASS_OFFSET)), metaclass) != 0:
        return
    # A metaclass is a counted class owner. The retaining store also retires
    # the previous relation.
    pcc_gc_store_ptr(
        cls, ptr_add(cls, PYCLASSOBJECT_METACLASS_OFFSET), metaclass,
    )
    # What a call of the class does can depend on it (_plain_class_init).
    _bump_class_attr_cache_epoch()


@c_abi_export("py_class_metaclass")
def py_class_metaclass(cls):
    """``cls``'s metaclass as a new reference, or NULL when it is type."""
    metaclass = _metaclass(cls)
    if ptr_is_null(metaclass) != 0:
        return null()
    if py_builtin_type_class_tag(metaclass) == PY_TYPE_CLASS:
        return null()
    py_incref(metaclass)
    return metaclass


@c_abi_export("py_class_derives_type")
def py_class_derives_type(cls) -> int:
    """1 when builtin type is on ``cls``'s MRO, that is ``cls`` is type or
    a metaclass."""
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0 and py_builtin_type_class_tag(owner) == PY_TYPE_CLASS:
            return 1
        index = index + 1
    return 0


@c_abi_export("pcc_class_type_new_message_append")
def _type_new_message_append(message, length: int, text) -> int:
    index: int = 0
    while load_i8(text, index) != 0 and length < 190:
        store_i8(message, length, load_i8(text, index))
        length = length + 1
        index = index + 1
    return length


@c_abi_export("py_type_new_from_objects")
def py_type_new_from_objects(metatype, name_obj, bases_obj, namespace, keywords):
    """``type.__new__(metatype, name, bases, namespace, **keywords)``.

    The new class records ``metatype`` as its metaclass, so ``type(cls)``,
    ``isinstance(cls, metatype)`` and metaclass attributes see it; type
    itself leaves the default. ``keywords``, a dict, None or NULL, goes to
    ``__init_subclass__``.
    """
    if py_class_derives_type(metatype) == 0:
        message = stack_alloc(200)
        length: int = _type_new_message_append(message, 0, cstr("type.__new__("))
        if _ptr_is_class(metatype):
            # type.__new__(int): int is not a subtype of type
            shown = load_ptr(metatype, PYCLASSOBJECT_NAME_OFFSET)
            length = _type_new_message_append(message, length, shown)
            length = _type_new_message_append(message, length, cstr("): "))
            length = _type_new_message_append(message, length, shown)
            length = _type_new_message_append(message, length, cstr(" is not a subtype of type"))
        else:
            length = _type_new_message_append(message, length, cstr("X): X is not a type object"))
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    if py_builtin_type_class_tag(metatype) == PY_TYPE_CLASS:
        return _class_new_from_objects(null(), name_obj, bases_obj, namespace, keywords)
    return _class_new_from_objects(metatype, name_obj, bases_obj, namespace, keywords)


@c_abi_export("py_type_new_from_call")
def py_type_new_from_call(args, keywords):
    """``type.__new__(*args, **keywords)`` for the tuple ``args``, whose first
    item is the metatype. ``keywords`` is a dict or None."""
    given: int = py_tuple_len(args)
    if given == 0:
        py_raise_owned(py_exc_new(3, cstr("type.__new__(): not enough arguments")))
        return null()
    metatype = py_tuple_get(args, 0)
    made = _type_new_over_operands(metatype, args, 1, keywords)
    py_decref(metatype)
    return made


def _type_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """The function ``type.__new__``: the native binder made its arguments
    into ``cls``, the tuple of the others and the dict of the keywords."""
    if py_tuple_len(args) != 3:
        py_raise_owned(py_exc_new(3, cstr("type.__new__(): not enough arguments")))
        return null()
    metatype = py_tuple_get(args, 0)
    operands = py_tuple_get(args, 1)
    keywords = py_tuple_get(args, 2)
    made = _type_new_over_operands(metatype, operands, 0, keywords)
    py_decref(keywords)
    py_decref(operands)
    py_decref(metatype)
    return made


def _type_new_over_operands(metatype, operands, first: int, keywords):
    """``type.__new__`` for the name, bases and namespace that ``operands``
    holds from index ``first`` on."""
    given: int = py_tuple_len(operands) - first
    made = null()
    if given == 3:
        name = py_tuple_get(operands, first)
        bases = py_tuple_get(operands, first + 1)
        namespace = py_tuple_get(operands, first + 2)
        made = py_type_new_from_objects(metatype, name, bases, namespace, keywords)
        py_decref(namespace)
        py_decref(bases)
        py_decref(name)
    elif py_class_derives_type(metatype) == 0:
        # That is the first thing it checks, and all it does then.
        made = py_type_new_from_objects(metatype, null(), null(), null(), null())
    else:
        count = stack_alloc(24)
        _member_decimal(count, given)
        parts = stack_alloc(3 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("type.__new__() takes exactly 3 arguments ("))
        store_ptr(parts, C_POINTER_SIZE, count)
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr(" given)"))
        _super_raise_message(3, parts, 3)
    return made


def _check_prepared_namespace(metaclass, namespace) -> int:
    """0 when ``namespace``, which ``metaclass.__prepare__()`` returned, has
    subscripts as a class body needs, or -1 with TypeError set."""
    if _ptr_is_instance(namespace):
        owner = pcc_gc_load_ptr(namespace, ptr_add(namespace, PYINSTANCEOBJECT_CLS_OFFSET))
        # dict is no entry of its subclasses' MRO, so the lookup finds only a
        # __getitem__ that one of them defines.
        if py_dict_check(namespace) != 0 or ptr_is_null(py_class_lookup(owner, cstr("__getitem__"))) == 0:
            return 0
    else:
        tag: int = PY_TYPE_INT if is_tagged_int(namespace) else load_i32(namespace, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if not (tag == PY_TYPE_NONE or tag == PY_TYPE_BOOL or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
                or tag == PY_TYPE_SET or tag == PY_TYPE_FUNC or tag == PY_TYPE_CLASS or tag == PY_TYPE_EXC):
            return 0
    shown = py_obj_type_name(namespace)
    if ptr_is_null(shown) != 0:
        return -1
    parts = stack_alloc(3 * C_POINTER_SIZE)
    owner_name = cstr("<metaclass>")
    if _ptr_is_class(metaclass):
        owner_name = load_ptr(metaclass, PYCLASSOBJECT_NAME_OFFSET)
    store_ptr(parts, 0, owner_name)
    store_ptr(parts, C_POINTER_SIZE, cstr(".__prepare__() must return a mapping, not "))
    store_ptr(parts, 2 * C_POINTER_SIZE, py_str_utf8(shown))
    _super_raise_message(3, parts, 3)
    py_decref(shown)
    return -1


def _metaclass_hook_was_skipped(cls, metaclass) -> int:
    """1, with NotImplementedError set, when ``metaclass`` has a Python
    ``__new__`` or ``__prepare__`` that should have made ``cls``."""
    index: int = 0
    while index < 2:
        name = cstr("__new__") if index == 0 else cstr("__prepare__")
        hook = _class_lookup_in_mro(metaclass, name)
        if ptr_is_null(hook) == 0:
            parts = stack_alloc(6 * C_POINTER_SIZE)
            store_ptr(parts, 0, cstr("the statement of class '"))
            store_ptr(parts, C_POINTER_SIZE, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' finds its metaclass '"))
            store_ptr(parts, 3 * C_POINTER_SIZE, load_ptr(metaclass, PYCLASSOBJECT_NAME_OFFSET))
            store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' only when it runs, too late to call its "))
            store_ptr(parts, 5 * C_POINTER_SIZE, name)
            _super_raise_message(11, parts, 6)
            return 1
        index = index + 1
    return 0


# The owned roots of resolving a class statement's bases, whose
# ``__mro_entries__`` run Python code.
_RESOLVE_WRITTEN = 0
_RESOLVE_RESULT = 1
_RESOLVE_BASE = 2
_RESOLVE_HOOK = 3
_RESOLVE_ARGS = 4
_RESOLVE_ENTRIES = 5
_RESOLVE_COUNT = 6
define_global_i32("pcc_class_resolve_bases_map", _RESOLVE_COUNT)


def _resolve_slot(slots, index: int):
    return load_ptr(slots, index * C_POINTER_SIZE)


def _resolve_drop(slots, index: int) -> None:
    py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))


@c_abi_export("py_class_resolve_bases")
def py_class_resolve_bases(bases):
    """``types.resolve_bases(bases)`` for the tuple of a class statement's
    base values: one that is no class and has an ``__mro_entries__`` gives way
    to the items of the tuple that returns (Language Reference 3.3.3.1).

    A new reference, to ``bases`` itself when nothing changes, or NULL with
    an exception set.
    """
    slots = stack_alloc(_RESOLVE_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _RESOLVE_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_class_resolve_bases_map"), slots)
    pcc_gc_store_root(slots, bases)
    count: int = py_tuple_len(bases)
    index: int = 0
    while index < count and py_err_occurred() == 0:
        store_ptr(slots, _RESOLVE_BASE * C_POINTER_SIZE,
                  py_tuple_get(_resolve_slot(slots, _RESOLVE_WRITTEN), index))
        _class_resolve_base(slots, index)
        _resolve_drop(slots, _RESOLVE_ENTRIES)
        _resolve_drop(slots, _RESOLVE_BASE)
        index = index + 1
    out = null()
    if py_err_occurred() == 0:
        if ptr_is_null(_resolve_slot(slots, _RESOLVE_RESULT)) != 0:
            out = _object_new_ref(_resolve_slot(slots, _RESOLVE_WRITTEN))
        else:
            out = py_tuple_from_list(_resolve_slot(slots, _RESOLVE_RESULT))
    index = 0
    while index < _RESOLVE_COUNT:
        _resolve_drop(slots, index)
        index = index + 1
    pcc_gc_frame_leave(slots)
    return out


def _class_resolve_base(slots, index: int) -> None:
    """Add what base ``index`` stands for to the list of a tuple in which a
    base has given way to others; that first one starts the list."""
    if _value_is_class(_resolve_slot(slots, _RESOLVE_BASE)) == 0:
        _class_mro_entries(slots)
        if py_err_occurred() != 0:
            return
    replaced: int = 0
    if ptr_is_null(_resolve_slot(slots, _RESOLVE_ENTRIES)) == 0:
        replaced = 1
    if ptr_is_null(_resolve_slot(slots, _RESOLVE_RESULT)) != 0:
        if replaced == 0:
            return
        store_ptr(slots, _RESOLVE_RESULT * C_POINTER_SIZE, py_list_new(0))
        if ptr_is_null(_resolve_slot(slots, _RESOLVE_RESULT)) != 0:
            return
        _resolve_append(slots, _RESOLVE_WRITTEN, index)
    if replaced != 0:
        _resolve_append(slots, _RESOLVE_ENTRIES,
                        py_tuple_len(_resolve_slot(slots, _RESOLVE_ENTRIES)))
    else:
        py_list_append(_resolve_slot(slots, _RESOLVE_RESULT), _resolve_slot(slots, _RESOLVE_BASE))


def _resolve_append(slots, source: int, count: int) -> None:
    """Append the first ``count`` items of the tuple in slot ``source``."""
    index: int = 0
    while index < count:
        item = py_tuple_get(_resolve_slot(slots, source), index)
        py_list_append(_resolve_slot(slots, _RESOLVE_RESULT), item)
        py_decref(item)
        index = index + 1


def _class_mro_entries(slots) -> None:
    """Fill the entries slot with ``base.__mro_entries__(bases)``; leave it
    empty when the base has no such method or an exception is set."""
    store_ptr(slots, _RESOLVE_HOOK * C_POINTER_SIZE,
              py_obj_getattr_maybe(_resolve_slot(slots, _RESOLVE_BASE), cstr("__mro_entries__")))
    if ptr_is_null(_resolve_slot(slots, _RESOLVE_HOOK)) != 0:
        if (py_err_occurred() != 0
                and py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0):  # AttributeError
            py_clear_exception()
        return
    store_ptr(slots, _RESOLVE_ARGS * C_POINTER_SIZE, py_tuple_new(1))
    if ptr_is_null(_resolve_slot(slots, _RESOLVE_ARGS)) == 0:
        py_tuple_set_item(_resolve_slot(slots, _RESOLVE_ARGS), 0, _resolve_slot(slots, _RESOLVE_WRITTEN))
        store_ptr(slots, _RESOLVE_ENTRIES * C_POINTER_SIZE,
                  py_obj_call(_resolve_slot(slots, _RESOLVE_HOOK), _resolve_slot(slots, _RESOLVE_ARGS), null()))
    _resolve_drop(slots, _RESOLVE_ARGS)
    _resolve_drop(slots, _RESOLVE_HOOK)
    entries = _resolve_slot(slots, _RESOLVE_ENTRIES)
    if ptr_is_null(entries) == 0 and (is_tagged_int(entries) != 0 or load_i32(
            entries, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE):
        _resolve_drop(slots, _RESOLVE_ENTRIES)
        py_raise_owned(py_exc_new(3, cstr("__mro_entries__ must return a tuple")))


@c_abi_export("pcc_class_value_is_class")
def _value_is_class(value) -> int:
    """1 for a class, a C extension type included."""
    if _ptr_is_class(value):
        return 1
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    if pcc_capi_is_type_object_value(value) != 0:
        return 1
    return 0


@c_abi_export("py_class_record_orig_bases")
def py_class_record_orig_bases(namespace, bases, written) -> int:
    """Store the tuple ``written`` as ``__orig_bases__`` when resolving it gave
    other ``bases``. 0, or -1 with an exception set."""
    if ptr_eq(bases, written) != 0:
        return 0
    key = py_str_new(cstr("__orig_bases__"), 14)
    if ptr_is_null(key) != 0:
        return -1
    status: int = py_obj_setitem(namespace, key, written)
    py_decref(key)
    if status != 0 or py_err_occurred() != 0:
        return -1
    return 0


# Class statement metaclass selection owns the resolved tuple, keywords and
# each type candidate across builtin type creation and exception cleanup.
_META_WINNER = 0
_META_BASES = 1
_META_KEYWORDS = 2
_META_KEY = 3
_META_BASE = 4
_META_OTHER = 5
_META_COUNT = 6
define_global_i32("pcc_class_metaclass_selection_map", _META_COUNT)


def _metaclass_base_type(slots, index: int, output: int) -> int:
    store_ptr(slots, _META_BASE * C_POINTER_SIZE,
              py_tuple_get(_resolve_slot(slots, _META_BASES), index))
    if ptr_is_null(_resolve_slot(slots, _META_BASE)) != 0:
        return -1
    # The actual type, not a base's __class__ attribute or a class-only
    # metaclass accessor. This includes a non-class value that survived
    # __mro_entries__ resolution.
    store_ptr(slots, output * C_POINTER_SIZE,
              py_type_builtin(_resolve_slot(slots, _META_BASE)))
    _resolve_drop(slots, _META_BASE)
    if ptr_is_null(_resolve_slot(slots, output)) != 0 or py_err_occurred() != 0:
        return -1
    return 0 if _value_is_class(_resolve_slot(slots, output)) != 0 else -1


def _metaclass_subtype(derived, base) -> int:
    # Like PyType_IsSubtype, never run __subclasscheck__. A foreign type
    # token is not a PCC class header and must use the real C-type relation.
    if _ptr_is_class(derived) and _ptr_is_class(base):
        return _class_mro_holds(derived, base)
    return py_obj_issubclass_real(derived, base)


def _metaclass_select_body(slots) -> int:
    winner_slot = ptr_add(slots, _META_WINNER * C_POINTER_SIZE)
    other_slot = ptr_add(slots, _META_OTHER * C_POINTER_SIZE)
    keywords = _resolve_slot(slots, _META_KEYWORDS)
    if ptr_is_null(keywords) == 0 and ptr_eq(keywords, global_load_ptr("py_None")) == 0:
        store_ptr(slots, _META_KEY * C_POINTER_SIZE, py_str_new(cstr("metaclass"), 9))
        if ptr_is_null(_resolve_slot(slots, _META_KEY)) != 0:
            return -1
        store_ptr(winner_slot, 0,
                  py_dict_get(_resolve_slot(slots, _META_KEYWORDS), _resolve_slot(slots, _META_KEY)))
        if py_err_occurred() != 0:
            return -1
        if ptr_is_null(load_ptr(winner_slot, 0)) == 0:
            if py_dict_del(_resolve_slot(slots, _META_KEYWORDS), _resolve_slot(slots, _META_KEY)) != 0:
                return -1
            if py_err_occurred() != 0:
                return -1
        _resolve_drop(slots, _META_KEY)
    count: int = py_tuple_len(_resolve_slot(slots, _META_BASES))
    index: int = 0
    if ptr_is_null(load_ptr(winner_slot, 0)) != 0:
        if count != 0:
            if _metaclass_base_type(slots, 0, _META_WINNER) != 0:
                return -1
            index = 1
        else:
            store_ptr(winner_slot, 0, py_builtin_type_for_tag(PY_TYPE_CLASS))
            if ptr_is_null(load_ptr(winner_slot, 0)) != 0:
                return -1
    # An explicitly supplied non-type metaclass is a callable, not a
    # candidate for the most-derived-type calculation.
    if _value_is_class(load_ptr(winner_slot, 0)) == 0:
        return 0
    while index < count:
        if _metaclass_base_type(slots, index, _META_OTHER) != 0:
            return -1
        holds: int = _metaclass_subtype(load_ptr(winner_slot, 0), load_ptr(other_slot, 0))
        if holds < 0 or py_err_occurred() != 0:
            return -1
        if holds != 0:
            _resolve_drop(slots, _META_OTHER)
        else:
            holds = _metaclass_subtype(load_ptr(other_slot, 0), load_ptr(winner_slot, 0))
            if holds < 0 or py_err_occurred() != 0:
                return -1
            if holds == 0:
                py_raise_owned(py_exc_new(3, cstr(
                    "metaclass conflict: the metaclass of a derived class must be a "
                    "(non-strict) subclass of the metaclasses of all its bases")))
                return -1
            _resolve_drop(slots, _META_WINNER)
            if pcc_gc_root_move(winner_slot, other_slot) != 0:
                return -1
        index = index + 1
    return 0


@c_abi_export("py_metaclass_for_bases")
def py_metaclass_for_bases(bases, keywords):
    """Select the most-derived metaclass of a class statement's resolved bases.

    Without an explicit metaclass the initial candidate is the actual type of
    the first resolved base, or type for no bases. The header's metaclass
    keyword is consumed. An explicitly supplied non-type callable bypasses
    the subtype calculation. Return a new reference, or NULL with an error.
    """
    slots = stack_alloc(_META_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _META_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_class_metaclass_selection_map"), slots)
    pcc_gc_store_root(ptr_add(slots, _META_BASES * C_POINTER_SIZE), bases)
    pcc_gc_store_root(ptr_add(slots, _META_KEYWORDS * C_POINTER_SIZE), keywords)
    status: int = _metaclass_select_body(slots)
    if status != 0:
        py_runtime_error_if_unset(cstr("metaclass selection"),
                                  cstr("selection failed without an exception"))
    index: int = _META_COUNT - 1
    while index > _META_WINNER:
        _resolve_drop(slots, index)
        index = index - 1
    if status != 0 or py_err_occurred() != 0:
        _resolve_drop(slots, _META_WINNER)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(slots)


@c_abi_export("py_metaclass_prepare")
def py_metaclass_prepare(metaclass, name, bases, keywords):
    """The namespace a class body fills: what ``metaclass.__prepare__(name,
    bases, **keywords)`` returns, or an empty dict, type's own answer.

    ``keywords`` is a dict or None. A new reference, or NULL with an
    exception set.
    """
    # A metaclass can be a callable object. A class built by type() can
    # also hold the descriptor only in its namespace. Look up the hook
    # once and distinguish an absent attribute from a failing call.
    hook = py_obj_getattr_maybe(metaclass, cstr("__prepare__"))
    if ptr_is_null(hook) != 0:
        if py_err_occurred() != 0:
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                return null()
            py_clear_exception()
        return py_dict_new()
    namespace = null()
    args = py_tuple_new(2)
    if ptr_is_null(args) == 0:
        py_tuple_set_item(args, 0, name)
        py_tuple_set_item(args, 1, bases)
        namespace = py_obj_call(hook, args, keywords)
        py_decref(args)
    py_decref(hook)
    if ptr_is_null(namespace) != 0:
        return null()
    if _check_prepared_namespace(metaclass, namespace) == 0:
        return namespace
    py_decref(namespace)
    return null()


def _class_cell_raise(held, name, made) -> None:
    """CPython's error for a ``__class__`` cell that holds ``held``, or NULL,
    instead of the class ``made`` that the statement of ``name`` got."""
    shown_name = py_obj_repr(name)
    shown_made = py_obj_repr(made)
    shown_held = null()
    if ptr_is_null(held) == 0:
        shown_held = py_obj_repr(held)
    if py_err_occurred() == 0:
        # RuntimeError for an empty cell, TypeError for another class.
        tag: int = 7
        parts = stack_alloc(7 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("__class__ not set"))
        store_ptr(parts, C_POINTER_SIZE, cstr(""))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr(" defining "))
        store_ptr(parts, 3 * C_POINTER_SIZE, py_str_utf8(shown_name))
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr(" as "))
        store_ptr(parts, 5 * C_POINTER_SIZE, py_str_utf8(shown_made))
        store_ptr(parts, 6 * C_POINTER_SIZE,
                  cstr(". Was __classcell__ propagated to type.__new__?"))
        if ptr_is_null(held) == 0:
            tag = 3
            store_ptr(parts, 0, cstr("__class__ set to "))
            store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown_held))
            store_ptr(parts, 6 * C_POINTER_SIZE, cstr(""))
        _super_raise_message(tag, parts, 7)
    if ptr_is_null(shown_held) == 0:
        py_decref(shown_held)
    if ptr_is_null(shown_made) == 0:
        py_decref(shown_made)
    if ptr_is_null(shown_name) == 0:
        py_decref(shown_name)


@c_abi_export("py_metaclass_call")
def py_metaclass_call(metaclass, name, bases, namespace, keywords, cell):
    """``metaclass(name, bases, namespace, **keywords)``, the step of a class
    statement that makes the class.

    ``keywords`` is a dict or None. ``cell`` is the ``__class__`` cell the
    namespace carries as ``__classcell__``, or NULL. A new reference, or
    NULL with an exception set.
    """
    made = null()
    args = py_tuple_new(3)
    if ptr_is_null(args) == 0:
        py_tuple_set_item(args, 0, name)
        py_tuple_set_item(args, 1, bases)
        py_tuple_set_item(args, 2, namespace)
        made = py_obj_call(metaclass, args, keywords)
        py_decref(args)
    if ptr_is_null(made) == 0 and ptr_is_null(cell) == 0 and _ptr_is_class(made):
        held = py_list_get(cell, 0)
        filled: int = ptr_eq(held, made)
        if filled == 0:
            _class_cell_raise(held, name, made)
        if ptr_is_null(held) == 0:
            py_decref(held)
        if filled == 0:
            py_decref(made)
            return null()
    return made


@c_abi_export("py_class_metaclass_init")
def py_class_metaclass_init(cls, statement: int) -> int:
    """``type(cls).__init__(cls, name, bases, namespace)`` for a class a
    class statement made, as type.__call__ runs it after ``__new__``.

    Only a metaclass's own ``__init__`` runs; type's only checks its
    arguments. The namespace is a copy of the class's, as type.__new__
    copies the one it was given. 0, or -1 with the hook's exception set.

    Bit 1 of ``statement`` is set when the class statement names no bases;
    the metaclass then gets none, not object.
    Bit 0 is set when the class statement could not know the metaclass,
    which a base of another module or an expression gave it. Its
    ``__prepare__`` and ``__new__`` have not run then, and cannot any more.
    """
    metaclass = py_class_metaclass(cls)
    if ptr_is_null(metaclass) != 0:
        return 0
    if (statement & 1) != 0 and _metaclass_hook_was_skipped(cls, metaclass) != 0:
        py_decref(metaclass)
        return -1
    init = py_class_lookup(metaclass, cstr("__init__"))
    assigned: int = py_class_init_is_assigned(metaclass)
    py_decref(metaclass)  # The class holds it.
    if assigned == 0 and (ptr_is_null(init) != 0 or is_tagged_int(init) != 0
            or load_i32(init, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC):
        if py_err_occurred() != 0:
            return -1
        return 0
    # An assigned __init__ gets the class from its descriptor.
    first: int = 1 - assigned
    args = py_tuple_new(3 + first)
    if ptr_is_null(args) != 0:
        return -1
    if first != 0:
        py_tuple_set_item(args, 0, cls)
    shown = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    name = py_str_new(shown, strlen(shown))
    if ptr_is_null(name) != 0:
        py_decref(args)
        return -1
    py_tuple_set_item(args, first, name)
    py_decref(name)
    if (statement & 2) != 0:
        bases = py_tuple_new(0)
    else:
        bases = py_obj_getattr(cls, cstr("__bases__"))
    if ptr_is_null(bases) != 0:
        py_decref(args)
        return -1
    py_tuple_set_item(args, first + 1, bases)
    py_decref(bases)
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        py_decref(args)
        return -1
    own = _class_body_vars(cls)
    if ptr_is_null(own) == 0:
        py_dict_update(namespace, own)
        py_decref(own)
    if py_err_occurred() != 0:
        py_decref(namespace)
        py_decref(args)
        return -1
    py_tuple_set_item(args, first + 2, namespace)
    py_decref(namespace)
    if assigned != 0:
        status: int = py_class_assigned_init(cls, metaclass, args, null())
        py_decref(args)
        return -1 if status < 0 else 0
    result = py_func_call_kwargs(init, args, null())
    py_decref(args)
    if ptr_is_null(result) != 0:
        return -1
    py_decref(result)
    return 0


def _instance_new_other(cls) -> c_ptr:
    """``object.__new__(cls)`` for a value that is no pcc class: C code lays
    out the instances of a C type."""
    if ptr_is_null(cls) != 0 or py_err_occurred() != 0:
        return null()
    if pcc_capi_is_type_object_value(cls) == 0:
        shown = py_obj_type_name(cls)
        parts = stack_alloc(3 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("object.__new__(X): X is not a type object ("))
        store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr(")"))
        _super_raise_message(3, parts, 3)
        py_decref(shown)
        return null()
    empty = py_tuple_new(0)
    if ptr_is_null(empty) != 0:
        return null()
    result = pcc_capi_new_checked(_c_type_allocator(cls), cls, empty, null())
    py_decref(empty)
    return result


@c_abi_export("py_instance_new")
def py_instance_new(cls) -> c_ptr:
    if not _ptr_is_class(cls):
        return _instance_new_other(cls)
    cls = cls
    # object.__new__ refuses an abstract class (abc). The bit is set only on
    # classes this allocator serves (_abc_set_abstract_flag).
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _ABSTRACT_CLASS_FLAG) != 0:
        return _abc_refuse_instantiation(cls)
    n_fields_i32: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields_i32 < 0:
        n_fields_i32 = 0
    _class_seal_layout(cls)
    n_slots: int = _instance_storage_slot_count(cls)
    size: int = PYINSTANCEOBJECT_SIZE + n_slots * C_POINTER_SIZE
    type_tag_alloc: int = atomic_load_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET, "acquire")
    inst = pcc_gc_alloc(
        size,
        type_tag_alloc,
        0,
    )
    if ptr_is_null(inst) != 0:
        return null()
    memset(
        ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET),
        0,
        size - PYINSTANCEOBJECT_CLS_OFFSET,
    )
    store_i64(inst, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    store_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag_alloc)
    store_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET, cls)
    # An instance owns its class, as a CPython object owns its heap type;
    # py_instance_dealloc releases it last.
    py_incref(cls)
    py_gc_track(inst)
    # The freshly allocated instance is already a new reference; keep this as
    # a raw pointer expression so return lowering does not retain it again.
    return ptr_add(inst, 0)


# A method can be called with any object as its ``self``: ``Other.show(own)``,
# ``Own.show = Other.show``. Compiled code knows the slot of a field only in the
# class around it, so it names the field too, by an immutable image constant.
# The slot counts where the class of the object has that name at it; in the
# module of that class it is mostly the same constant. Any other object is
# asked by name. A NULL name stands for no question: value classes and the
# runtime's own objects.
def _other_field(cls, idx: int, name) -> int:
    """Whether slot ``idx`` of the instances of ``cls`` has another field than
    ``name``, which is not the constant that the class has there."""
    return 1 if _strs_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0 else 0


def _field_elsewhere(inst, name):
    """The read of a field that ``inst`` has in no slot of the asked number."""
    return null() if ptr_is_null(name) != 0 else py_obj_get_declared_field(inst, name)


def _field_alone(inst, idx: int, name):
    """`py_instance_get_field` for a bound field while the process has one
    thread, or NULL when that has to decide, and then nothing has happened.
    pcc/proof/lone_field.py."""
    if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0 or idx < 0:
        return null()
    tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return null()
    cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
    place: int = idx * C_POINTER_SIZE
    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) or (
            ptr_to_int(name) != 0
            and ptr_to_int(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), place)) != ptr_to_int(name)):
        return null()
    # _FIELD_MAY_BE_DESCRIPTOR of some class, early or late
    if (load_i32(global_addr("pcc_class_store_hooks"), 0) & 0x404) != 0 and (_class_store_flags(cls) & _FIELD_MAY_BE_DESCRIPTOR) != 0:
        return null()
    field = load_ptr(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + place)
    if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
        return field
    return null()


@c_abi_export("py_instance_get_field")
def py_instance_get_field(inst, idx: int):
    return py_instance_get_field_named(inst, idx, null())


@c_abi_export("py_instance_get_field_named")
def py_instance_get_field_named(inst, idx: int, name):
    """``self.<name>`` in a method of a class that keeps the field in slot
    ``idx``, whatever object ``self`` is."""
    # _field_alone has one caller, so that it is inlined there.
    alone = _field_alone(inst, idx, name)
    if ptr_is_null(alone) == 0:
        return alone
    # The rest is a function of its own: it has a frame.
    return _field_read(inst, idx, name)


def _field_read(inst, idx: int, name):
    # Every static `self.field` read lands here.
    if ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0:
        return _field_elsewhere(inst, name)
    if pcc_gc_granule_is_object_start(inst) != 1 and pcc_gc_pointer_is_managed(inst) == 0:
        return null()
    tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return _field_elsewhere(inst, name)
    cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
    if ptr_is_null(cls) != 0:
        return null()
    if load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASS:
        return null()
    if idx < 0 or idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):
        return _field_elsewhere(inst, name)
    if ptr_is_null(name) == 0 and ptr_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0 and _other_field(cls, idx, name) != 0:
        return _field_elsewhere(inst, name)
    # _FIELD_MAY_BE_DESCRIPTOR of some class, early or late
    if (load_i32(global_addr("pcc_class_store_hooks"), 0) & 0x404) != 0:
        if (_class_store_flags(cls) & _FIELD_MAY_BE_DESCRIPTOR) != 0:
            return _instance_missing_field_lookup(inst, idx)
    word: int = atomic_load_i64(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, "relaxed")
    if (word & 1) != 0 or (word != 0 and pcc_gc_retain_alone(int_to_ptr(word)) != 0):
        return int_to_ptr(word)
    field_out = stack_alloc(C_POINTER_SIZE)
    if _instance_field_load(
        inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, field_out,
    ) != 0:
        return null()
    field = load_ptr(field_out, 0)
    if ptr_is_null(field) != 0:
        return _instance_unbound_field_read(inst, cls, idx)
    return field


# Field sites: which slot holds `name` in instances of one class. Compiled code
# that only expects a class (an annotation or an inferred local type) reads and
# writes a declared field through these entries, so any object can arrive. Its
# `name` is an immutable image constant, so an entry is keyed by the address of
# the name and a hit compares no bytes. Only a FIELD resolution is recorded: no
# data descriptor or builtin member answers for the name. The class epoch
# retires an entry as it does the resolution it came from.
#   +0 class  +8 name address  +16 epoch
#   +20 byte offset of the field; bit 0 is set where a read may use it too,
#       because the class is known to have no `__getattribute__`
define_thread_local_ptr_null("py_field_site_table")
_FIELD_SITE_ENTRIES = 16384
_FIELD_SITE_ENTRY_SIZE = 24


@c_abi_export("py_class_thread_exit")
def py_class_thread_exit() -> None:
    """Free the attribute tables of a thread that ends."""
    free(global_load_ptr("py_attr_resolution_table"))
    global_store_ptr("py_attr_resolution_table", null())
    free(global_load_ptr("py_attr_no_getattribute_table"))
    global_store_ptr("py_attr_no_getattribute_table", null())
    free(global_load_ptr("py_field_site_table"))
    global_store_ptr("py_field_site_table", null())
    py_class_special_thread_exit()


def _field_site_slot(table, cls, name):
    slot: int = (
        (ptr_to_int(cls) >> 4) ^ ptr_to_int(name)
    ) & (_FIELD_SITE_ENTRIES - 1)
    return ptr_add(table, slot * _FIELD_SITE_ENTRY_SIZE)


def _field_site_record(obj, name) -> None:
    """Record the slot of `name` for the class of `obj` if the ordinary
    lookup has already proved that the slot alone answers."""
    if not _ptr_is_instance(obj):
        return
    cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    # Builtin types and exceptions answer some names before their fields.
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return
    if _instance_exc_member(cls, name) != 0:
        return
    resolution = _attr_res_find(cls, name, _ATTR_RES_FIELD)
    if ptr_is_null(resolution) != 0:
        return
    table = global_load_ptr("py_field_site_table")
    if ptr_is_null(table) != 0:
        table = malloc(_FIELD_SITE_ENTRIES * _FIELD_SITE_ENTRY_SIZE)
        if ptr_is_null(table) != 0:
            return
        memset(table, 0, _FIELD_SITE_ENTRIES * _FIELD_SITE_ENTRY_SIZE)
        global_store_ptr("py_field_site_table", table)
    entry = _field_site_slot(table, cls, name)
    store_ptr(entry, 0, cls)
    store_ptr(entry, 8, name)
    store_i32(entry, 16, load_i32(resolution, 8))
    offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(resolution, 16) * C_POINTER_SIZE
    store_i32(entry, 20, offset | _no_getattribute_known(cls))


def _field_site_offset(obj, name) -> int:
    """The recorded byte offset of field `name` in `obj`, with its read bit,
    or 0."""
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return 0
    tag: int = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    table = global_load_ptr("py_field_site_table")
    if ptr_is_null(table) != 0:
        return 0
    cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    entry = _field_site_slot(table, cls, name)
    if ptr_eq(load_ptr(entry, 0), cls) == 0 or ptr_eq(load_ptr(entry, 8), name) == 0:
        return 0
    if load_i32(entry, 16) != _class_attr_cache_epoch():
        return 0
    return load_i32(entry, 20)


@c_abi_export("py_obj_get_declared_field")
def py_obj_get_declared_field(obj, name):
    """`obj.name` (a new reference) for any object, fast when `name` is a
    stored field of its class. `name` must be an immutable image constant."""
    offset: int = _field_site_offset(obj, name)
    if (offset & 1) != 0:
        word: int = atomic_load_i64(obj, offset - 1, "relaxed")
        if (word & 1) != 0 or (word != 0 and pcc_gc_retain_alone(int_to_ptr(word)) != 0):
            return int_to_ptr(word)
        out = stack_alloc(C_POINTER_SIZE)
        if _instance_field_load(obj, offset - 1, out) != 0:
            return null()
        field = load_ptr(out, 0)
        if ptr_is_null(field) == 0:
            return field
        # An unbound slot: the instance dict, the class or __getattr__ answers.
        return py_obj_getattr(obj, name)
    _field_site_record(obj, name)
    return py_obj_getattr(obj, name)


def _store_declared_field(obj, name, value, through_object: int) -> int:
    offset: int = _field_site_offset(obj, name)
    if offset != 0:
        cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
        # object.__setattr__ skips the class hook, but still respects data
        # descriptors. Only a live FIELD resolution rules those out.
        if ((through_object != 0 or _class_may_hook_stores(cls) == 0)
                and ptr_is_null(_instance_fields_dict(obj, cls)) != 0):
            pcc_gc_store_field_ptr(obj, ptr_add(obj, offset & -2), value)
            return 0
    else:
        _field_site_record(obj, name)
    if through_object != 0:
        return py_obj_generic_setattr(obj, name, value)
    return py_obj_setattr(obj, name, value)


@c_abi_export("py_obj_set_declared_field")
def py_obj_set_declared_field(obj, name, value) -> int:
    """`obj.name = value` for any object, as py_obj_get_declared_field reads
    it. A negative result raised an error or found no such attribute."""
    return _store_declared_field(obj, name, value, 0)


@c_abi_export("py_obj_generic_set_declared_field")
def py_obj_generic_set_declared_field(obj, name, value) -> int:
    """object.__setattr__ with an immutable image constant for the name."""
    return _store_declared_field(obj, name, value, 1)


@c_abi_export("py_instance_set_field_named")
def py_instance_set_field_named(inst, idx: int, value, name) -> int:
    """py_instance_set_field where any object can be ``self``: a store of a
    generated ``__init__``, past any ``__setattr__``."""
    if idx >= 0 and _ptr_is_instance(inst):
        cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
        if idx < load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) and _other_field(cls, idx, name) == 0:
            py_instance_set_field(inst, idx, value)
            return 0
    return py_obj_generic_set_declared_field(inst, name, value)


@c_abi_export("py_instance_load_stored_field")
def py_instance_load_stored_field(inst, idx: int, out) -> int:
    """Read an instance state slot without performing attribute lookup.

    A successful read owns the value in out. NULL means the slot is unbound.
    The caller handles dictionary-backed state separately.
    """
    if not _ptr_is_instance(inst) or idx < 0:
        py_raise_owned(py_exc_new(3, cstr("invalid instance state field")))
        return -1
    inst = inst
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):
        py_raise_owned(py_exc_new(3, cstr("invalid instance state field")))
        return -1
    return _instance_field_load(
        inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, out,
    )


def _instance_unbound_field_read(inst, cls, idx: int):
    """A read of field `idx` whose slot is empty: the value from the dict
    holding the instance's fields, else the ordinary lookup (class default,
    __getattr__, AttributeError)."""
    fields_dict = _instance_fields_dict(inst, cls)
    if ptr_is_null(fields_dict) == 0:
        held = _instance_fields_dict_load(fields_dict, cls, idx)
        if ptr_is_null(held) == 0:
            return held
        if py_err_occurred() != 0:
            return null()
    return _instance_missing_field_lookup(inst, idx)


@c_abi_export("pcc_class_instance_field_load")
def _instance_field_load(inst, offset: int, out) -> int:
    """Store the field at ``offset`` into ``out`` as a new reference.

    NULL in ``out`` is an unbound field; a negative result raised an error.
    Writers swap a field inside a graph transaction and release the value
    they displaced after it. While other carriers run, the load and retain
    share one transaction too, or that value can be freed between them. As
    in py_list_get, acquiring or leaving the transaction can park, so on a
    moving collector the receiver and the result stay rooted across it.
    """
    store_ptr(out, 0, null())
    # NULL, a tagged int and the image's static singletons are never
    # freed and need no count: one word load, which sees the field
    # before or after any concurrent store, returns them without the
    # transaction. Only the address is examined, never a header.
    word: int = atomic_load_i64(inst, offset, "relaxed")
    immediate = int_to_ptr(word)
    if (
        word == 0
        or (word & 1) != 0
        or ptr_eq(immediate, global_addr("py_none_storage")) != 0
        or ptr_eq(immediate, global_addr("py_true_storage")) != 0
        or ptr_eq(immediate, global_addr("py_false_storage")) != 0
    ):
        store_ptr(out, 0, immediate)
        return 0
    if pcc_gc_retain_alone(immediate) != 0:
        store_ptr(out, 0, immediate)
        return 0
    if _fields_lock_themselves() != 0:
        # The field's writers and the concurrent marker hold this same lock.
        owned_plan = stack_alloc(56)
        pcc_container_lock(inst)
        owned = pcc_gc_retain_plan_prepare_locked(owned_plan, load_ptr(inst, offset))
        pcc_container_unlock(inst)
        pcc_gc_retain_plan_finish(owned_plan)
        store_ptr(out, 0, owned)
        return 0
    # GC0 never relocates: one transaction around the load and retain,
    # unless acquiring it parked through a backend switch.
    pcc_py_gc_minor_graph_lock()
    shared = load_ptr(inst, offset)
    if ptr_is_null(shared) == 0:
        py_incref(shared)
    pcc_py_gc_minor_graph_unlock()
    store_ptr(out, 0, shared)
    return 0


def _instance_field_clear(inst, offset: int) -> int:
    """Unbind the field at ``offset`` in one graph transaction.

    Returns 1 when it was bound, 0 when it was not, and -1 for a raised
    error. Two concurrent deletions find it bound once; the displaced value
    is released once, after the transaction. The receiver stays rooted
    across acquiring it, which can park.
    """
    receiver_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(receiver_slot, 0, inst)
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, inst, _gc_backend_selected_fast())
    own_lock: int = _fields_lock_themselves()
    if own_lock != 0:
        # GC0 does not move the receiver: its lock is the writers' lock.
        pcc_container_lock(inst)
    else:
        pcc_py_gc_minor_graph_lock()
    receiver = load_ptr(receiver_slot, 0)
    slot = ptr_add(receiver, offset)
    bound: int = 0
    if ptr_is_null(pcc_gc_load_ptr(receiver, slot)) == 0:
        bound = pcc_gc_store_ptr_plan_commit_locked(plan, receiver, slot, null())
    if own_lock != 0:
        pcc_container_unlock(inst)
    else:
        pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(plan)
    return bound


def _instance_missing_field_lookup(inst, idx: int, default_only: int = 0):
    """A valid but unbound physical slot still obeys ordinary lookup.

    NULL is absence, not Python None. Resolve the stable field name and let
    semantic lookup handle class defaults, descriptors, __getattr__, and the
    missing-attribute exception. Invalid indices never enter this helper.
    """
    return _instance_lookup_rooted(inst, idx, null(), default_only)


def _instance_lookup_rooted(inst, idx: int, name, lookup_kind: int):
    """Keep lookup inputs current while the rooted callback path runs.

    A nonnegative index resolves an unbound physical field's stable name;
    otherwise the caller supplies the attribute name. Lookup kinds are normal
    (0), default (1), custom __getattribute__ (2), vars (3), __getattr__
    after a descriptor raised the pending AttributeError (4) and default
    without __getattr__ (5).  The vars route selects a canonical module
    namespace after input admission; other instances retain the existing
    fixed-field snapshot path.
    """
    roots = stack_alloc(3 * C_POINTER_SIZE)
    handles = stack_alloc(3 * C_POINTER_SIZE)
    memset(roots, 0, 3 * C_POINTER_SIZE)
    memset(handles, 0, 3 * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    inst = inst
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if lookup_kind == _INSTANCE_LOOKUP_VARS and not _ptr_is_class(cls):
        pcc_py_gc_minor_graph_unlock()
        py_raise_owned(py_exc_new(3, cstr("vars() argument has no __dict__")))
        return null()
    store_ptr(roots, 0, inst)
    store_ptr(roots, C_POINTER_SIZE, cls)
    index: int = 0
    while index < 3:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(roots, index * C_POINTER_SIZE))
        if ptr_is_null(handle) != 0:
            break
        store_ptr(handles, index * C_POINTER_SIZE, handle)
        index = index + 1
    pcc_py_gc_minor_graph_unlock()
    if index == 3:
        cls = pcc_gc_load_ptr(null(), ptr_add(roots, C_POINTER_SIZE))
        if idx >= 0:
            names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
            name = load_ptr(names, idx * C_POINTER_SIZE)
        if lookup_kind == _INSTANCE_LOOKUP_VARS:
            # The admitted receiver and class stay rooted while read barriers
            # may park. Canonical runtime module objects own their live dict;
            # class names and matching field layouts do not prove that type.
            module_cls = int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))
            if ptr_is_null(module_cls) == 0 and ptr_eq(cls, module_cls) != 0:
                result = py_obj_getattr(pcc_gc_load_ptr(null(), roots), name)
            else:
                result = py_instance_vars(pcc_gc_load_ptr(null(), roots))
        elif lookup_kind == _INSTANCE_LOOKUP_CUSTOM and ptr_eq(cls, global_load_ptr("pcc_type_cls_super")) != 0:
            # Only the exact, immutable builtin has this hook. Keep the inputs
            # rooted and pass the name directly instead of boxing it for a
            # call to super.__getattribute__ that immediately unboxes it.
            result = _super_proxy_getattr(pcc_gc_load_ptr(null(), roots), name)
        elif lookup_kind != 0:
            result = _instance_getattr_default_rooted(
                pcc_gc_load_ptr(null(), roots), cls, name, lookup_kind - 1,
            )
        else:
            result = py_obj_getattr(pcc_gc_load_ptr(null(), roots), name)
        store_ptr(roots, 2 * C_POINTER_SIZE, result)
    cleanup_index: int = 0
    while cleanup_index < 3:
        handle = load_ptr(handles, cleanup_index * C_POINTER_SIZE)
        if ptr_is_null(handle) == 0:
            pcc_gc_scheduler_root_unregister_handle(handle)
        cleanup_index = cleanup_index + 1
    if index != 3:
        return _class_require_result(null(), cstr("instance field lookup"), cstr("instance field lookup root registration failed"))
    return pcc_gc_take_slot(ptr_add(roots, 2 * C_POINTER_SIZE))


@c_abi_export("py_instance_set_field")
def py_instance_set_field(inst, idx: int, value) -> None:
    if not _ptr_is_instance(inst):
        return
    if idx < 0:
        return
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if idx >= n_fields:
        return
    fields_dict = _instance_fields_dict(inst, cls)
    if ptr_is_null(fields_dict) == 0:
        _instance_moved_field_store(inst, fields_dict, cls, idx, value)
        return
    fields_base = ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET)
    pcc_gc_store_field_ptr(inst, ptr_add(fields_base, idx * C_POINTER_SIZE), value)


def _assign_field_past_slot(inst, cls, idx: int, value) -> int:
    """The hook or the descriptor that answers for a store in field ``idx``:
    0 when it ran, -1 with an exception, 1 when the store is the slot's."""
    flags: int = _class_store_flags(cls)
    name = load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE)
    if (flags & _STORES_MAY_HOOK) != 0:
        hooked: int = _run_store_hook(inst, cls, name, value, _SPECIAL_SETATTR)
        if hooked <= 0:
            return hooked
    if (flags & _FIELD_MAY_BE_DESCRIPTOR) != 0:
        return py_instance_setattr(inst, name, value)
    return 1


@c_abi_export("py_instance_assign_field")
def py_instance_assign_field(inst, idx: int, value) -> int:
    """``self.<field idx> = value`` in a method: the class's own
    ``__setattr__``, else a property or other data descriptor of that name,
    else the slot. Negative with an exception."""
    return py_instance_assign_field_named(inst, idx, value, null())


@c_abi_export("py_instance_assign_field_named")
def py_instance_assign_field_named(inst, idx: int, value, name) -> int:
    """``self.<name> = value`` in a method of a class that keeps the field in
    slot ``idx``, whatever object ``self`` is. It may fail without an
    exception, as py_obj_setattr."""
    if _field_store_alone(inst, idx, value, name) != 0:
        return 0
    return _field_assign(inst, idx, value, name)


def _assign_elsewhere(inst, value, name) -> int:
    """The store of a field that ``inst`` has in no slot of the asked number."""
    return 0 if ptr_is_null(name) != 0 else py_obj_set_declared_field(inst, name, value)


def _field_assign(inst, idx: int, value, name) -> int:
    # Asked first: a call. An exit from here without one would make the
    # outliner take the short way of the caller for a slow path.
    if not _ptr_is_instance(inst) or idx < 0:
        return _assign_elsewhere(inst, value, name)
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):
        return _assign_elsewhere(inst, value, name)
    if ptr_is_null(name) == 0 and ptr_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0 and _other_field(cls, idx, name) != 0:
        return _assign_elsewhere(inst, value, name)
    seen: int = load_i32(global_addr("pcc_class_store_hooks"), 0)
    if seen != 0:
        # _STORES_MAY_HOOK | _FIELD_MAY_BE_DESCRIPTOR in _class_store_flags(cls)
        if ((load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) | (seen >> 8)) & 5) != 0:
            hooked: int = _assign_field_past_slot(inst, cls, idx, value)
            if hooked <= 0:
                return hooked
    fields_dict = _instance_fields_dict(inst, cls)
    if ptr_is_null(fields_dict) == 0:
        return _instance_moved_field_store(inst, fields_dict, cls, idx, value)
    pcc_gc_store_field_ptr(
        inst, ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE), value,
    )
    return 0


@c_abi_export("py_valuebox_new")
def py_valuebox_new(cls) -> c_ptr:
    box = py_instance_new(cls)
    if ptr_is_null(box) != 0:
        return null()
    store_i32(box, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_VALUEBOX)
    # py_instance_new already returned a new reference.
    return ptr_add(box, 0)


@c_abi_export("py_valuebox_get_field")
def py_valuebox_get_field(box, idx: int):
    return py_instance_get_field(box, idx)


@c_abi_export("py_valuebox_set_field")
def py_valuebox_set_field(box, idx: int, value) -> None:
    py_instance_set_field(box, idx, value)


@c_abi_export("py_instance_getattr_default")
def py_instance_getattr_default(inst, name):
    """object.__getattribute__, which leaves __getattr__ to its caller."""
    if not _ptr_is_instance(inst):
        return null()
    if ptr_is_null(name) != 0:
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if _instance_exc_member(cls, name) != 0:
        return py_exc_state_attr(inst, name)
    return _instance_getattr_default_body(inst, cls, name, null(), null(), null(), 1)


def _instance_getattr_default(inst, cls, name):
    return _instance_getattr_default_body(inst, cls, name, null(), null(), null())


def _instance_lookup_hold(slots, owned, index: int, value, borrowed: int):
    """Keep one slow-lookup temporary current and owned across callbacks.

    Each slot is assigned once. Inputs are already protected by the missing
    field wrapper. Native method entries are not managed objects or owners.
    """
    if ptr_is_null(slots) != 0:
        return value
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    store_ptr(slot, 0, value)
    # ``owned`` marks a managed owner (1); a native method entry stays 0.
    store_i64(owned, index * C_POINTER_SIZE, 0)
    pcc_py_gc_minor_graph_lock()
    value = pcc_gc_load_ptr(null(), slot)
    store_ptr(slot, 0, value)
    if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
        if _ptr_can_have_header(value):
            store_i64(owned, index * C_POINTER_SIZE, 1)
            if borrowed != 0:
                py_incref(value)
    pcc_py_gc_minor_graph_unlock()
    return value


def _instance_lookup_release(slots, owned, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    value = load_ptr(slot, 0)
    if ptr_is_null(value) != 0:
        return
    if is_tagged_int(value) == 0 and load_i64(owned, index * C_POINTER_SIZE) == 0:
        # A raw native method pointer has no refcount.
        store_ptr(slot, 0, null())
        return
    # Clear the root before decref takes over ownership of the raw argument.
    py_decref(pcc_gc_take_slot(slot))


def _instance_getattr_default_rooted(inst, cls, name, custom_lookup: int):
    # result, class attribute, dynamic dict, dict key, method, callback key,
    # callback arguments, saved error. Input leases belong to the caller.
    slots = stack_alloc(8 * C_POINTER_SIZE)
    owned = stack_alloc(8 * C_POINTER_SIZE)
    handles = stack_alloc(8 * C_POINTER_SIZE)
    memset(slots, 0, 8 * C_POINTER_SIZE)
    memset(owned, 0, 8 * C_POINTER_SIZE)
    memset(handles, 0, 8 * C_POINTER_SIZE)
    count: int = 0
    while count < 8:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, count * C_POINTER_SIZE))
        if ptr_is_null(handle) != 0:
            break
        store_ptr(handles, count * C_POINTER_SIZE, handle)
        count = count + 1
    if count == 8:
        if custom_lookup == _INSTANCE_LOOKUP_GETATTR - 1:
            result = _descriptor_read_failed(inst, cls, name, slots, owned)
        elif custom_lookup == _INSTANCE_LOOKUP_GENERIC - 1:
            result = _instance_getattr_default_body(inst, cls, name, slots, owned, null(), 1)
        elif custom_lookup != 0:
            result = _instance_getattr_custom_body(inst, cls, name, slots, owned)
        else:
            result = _instance_getattr_default_body(inst, cls, name, slots, owned, null())
        _instance_lookup_hold(slots, owned, 0, result, 0)
    saved_error_index: int = 7
    saved_error_offset: int = saved_error_index * C_POINTER_SIZE
    if py_err_occurred() != 0:
        _instance_lookup_hold(slots, owned, saved_error_index, py_current_exception(), 1)
    # Release every owner once. The result and original exception survive
    # arbitrary finalizer callbacks.
    index: int = 6
    while index > 0:
        _instance_lookup_release(slots, owned, index)
        index = index - 1
    if ptr_is_null(load_ptr(slots, saved_error_offset)) == 0:
        py_raise(load_ptr(slots, saved_error_offset))
        _instance_lookup_release(slots, owned, saved_error_index)
    index = 0
    while index < count:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, index * C_POINTER_SIZE))
        index = index + 1
    if count != 8:
        return _class_require_result(null(), cstr("instance field lookup"),
                                     cstr("instance field temporary root registration failed"))
    return pcc_gc_take_slot(slots)


def _instance_lookup_descriptor(descriptor, inst, cls, slots, owned):
    if ptr_is_null(slots) != 0:
        return _descriptor_call_get(descriptor, inst, cls)
    if ptr_is_null(descriptor) != 0 or is_tagged_int(descriptor) != 0:
        return null()
    if _is_extension_value(descriptor):
        return _extension_descriptor_get(descriptor, inst, cls)
    tag: int = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_CLASSMETHOD:
        # Non-data lookup reaches here after the instance namespace. Bind
        # the actual receiver class, including inherited subclass access.
        return _classmethod_bind(descriptor, cls)
    if tag == PY_TYPE_STATICMETHOD:
        value = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET))
        py_incref(value)
        return value
    count: int = 3
    method = null()
    if tag == PY_TYPE_PROPERTY:
        method = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET))
        if ptr_eq(inst, global_load_ptr("py_None")) != 0:
            py_incref(descriptor)
            return descriptor
        if ptr_is_null(method) != 0:
            _property_raise_missing(descriptor, inst, cstr(" object has no getter"))
            return null()
        count = 1
    else:
        method = _descriptor_method(descriptor, cstr("__get__"), _SPECIAL_GET)
        if ptr_is_null(method) != 0:
            return pcc_slot_descriptor_access(descriptor, inst, null(), 0)
    method = _instance_lookup_hold(slots, owned, 4, method, 1)
    args = _instance_lookup_hold(slots, owned, 6, py_tuple_new(count), 0)
    if ptr_is_null(args) != 0:
        return _class_require_result(null(), cstr("py_tuple_new"),
                                     cstr("class callback argument tuple allocation failed"))
    if count == 1:
        py_tuple_set_item(args, 0, inst)
    else:
        py_tuple_set_item(args, 0, descriptor)
        if py_err_occurred() != 0:
            return null()
        py_tuple_set_item(args, 1, inst)
        if py_err_occurred() != 0:
            return null()
        py_tuple_set_item(args, 2, cls)
    if py_err_occurred() != 0:
        return null()
    return _class_require_result(
        py_obj_call(method, args, global_load_ptr("py_None")),
        cstr("descriptor __get__"),
        cstr("class callback returned NULL without setting an exception"),
    )


def _instance_lookup_call(method, inst, key, slots, owned, args_index: int):
    if _ptr_can_have_header(method):
        if load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
            prepend: int = _function_binds_instance(method)
            args = _instance_lookup_hold(slots, owned, args_index, py_tuple_new(1 + prepend), 0)
            if ptr_is_null(args) != 0:
                return _class_require_result(null(), cstr("py_tuple_new"),
                                             cstr("class callback argument tuple allocation failed"))
            if prepend != 0:
                py_tuple_set_item(args, 0, inst)
                if py_err_occurred() != 0:
                    return null()
            py_tuple_set_item(args, prepend, key)
            if py_err_occurred() != 0:
                return null()
            return py_obj_call(method, args, null())
    return call_ptr2(method, inst, key)


def _instance_getattr_custom_body(inst, cls, name, slots, owned):
    # Empty-field custom lookup uses the same temporary ownership frame as
    # default lookup. Function objects and native method pointers are distinct.
    method = _instance_lookup_hold(
        slots, owned, 4, _class_lookup_in_mro(cls, cstr("__getattribute__")), 1,
    )
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(method) != 0:
        return _instance_getattr_default_body(inst, cls, name, slots, owned, null())
    key = _instance_lookup_hold(slots, owned, 5, py_str_new(name, strlen(name)), 0)
    if ptr_is_null(key) != 0:
        return _class_require_result(null(), cstr("py_str_new"),
                                     cstr("instance attribute key allocation failed"))
    got = _instance_lookup_call(method, inst, key, slots, owned, 6)
    _class_require_result(got, cstr("__getattribute__"),
                          cstr("class callback returned NULL without setting an exception"))
    if ptr_is_null(got) == 0:
        return got
    if py_err_occurred() != 0:
        current = _instance_lookup_hold(slots, owned, 1, py_current_exception(), 1)
        attr_cls = py_exc_builtin_class(6)
        if ptr_is_null(attr_cls) == 0:
            if py_exc_matches(current, attr_cls) != 0:
                fallback = _instance_lookup_hold(
                    slots, owned, 2, _class_lookup_in_mro(cls, cstr("__getattr__")), 1,
                )
                if ptr_is_null(fallback) == 0:
                    py_clear_exception()
                    got = _instance_lookup_call(fallback, inst, key, slots, owned, 3)
                    return _class_require_result(
                        got, cstr("__getattr__"),
                        cstr("class callback returned NULL without setting an exception"),
                    )
    return null()


def _descriptor_read_failed(inst, cls, name, slots, owned, generic: int = 0):
    """What a lookup gives after ``__get__`` raised: NULL or, for an
    AttributeError of a class with ``__getattr__``, that method's answer
    unless the lookup is ``generic``."""
    if (generic != 0 or ptr_is_null(_class_lookup_in_mro(cls, cstr("__getattr__"))) != 0
            or py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0):
        return null()
    if ptr_is_null(slots) != 0:
        return _instance_lookup_rooted(inst, -1, name, _INSTANCE_LOOKUP_GETATTR)
    py_clear_exception()
    # The failed read is done with its temporaries.
    index: int = 6
    while index > 0:
        _instance_lookup_release(slots, owned, index)
        index = index - 1
    hook = _instance_lookup_hold(slots, owned, 4, _class_lookup_in_mro(cls, cstr("__getattr__")), 1)
    key = _instance_lookup_hold(slots, owned, 5, py_str_new(name, strlen(name)), 0)
    if ptr_is_null(key) != 0:
        return null()
    return _class_require_result(
        _instance_lookup_call(hook, inst, key, slots, owned, 6), cstr("__getattr__"),
        cstr("class callback returned NULL without setting an exception"),
    )


def _instance_getattr_default_body(inst, cls, name, slots, owned, out_self, generic: int = 0):
    """The lookup of a class without `__getattribute__`, for an instance the
    caller validated, with its class `cls` and a non-NULL `name`. `generic`
    leaves the class's `__getattr__` out."""
    # `__class__` and `__dict__` return below before any outcome is recorded,
    # so a cached entry can never answer for them.
    field_fallback_rooted: int = 0
    if ptr_is_null(slots) == 0:
        field_fallback_rooted = 1
    entry = _attr_res_find_any(cls, name)
    if field_fallback_rooted != 0:
        # Resolve mutable descriptors afresh on the uncommon empty-slot path.
        entry = null()
    # A generic lookup can reach an empty field without the indexed getter.
    # Protect its newly exposed allocating/callback path, while keeping the
    # populated field-cache hit constant-time. The rooted helper enters this
    # body with the guard disabled rather than recursively looking up itself.
    if field_fallback_rooted == 0:
        if ptr_is_null(entry) != 0 or load_i32(entry, 12) == _ATTR_RES_DATA_DESCRIPTOR:
            empty_index: int = _lookup_field_index(cls, name)
            if empty_index >= 0:
                inst = inst
                empty_value = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + empty_index * C_POINTER_SIZE))
                if ptr_is_null(empty_value) != 0:
                    return _instance_missing_field_lookup(
                        inst, empty_index, 1 if generic == 0 else _INSTANCE_LOOKUP_GENERIC)
    if ptr_is_null(entry) == 0:
        kind: int = load_i32(entry, 12)
        if kind == _ATTR_RES_FIELD:
            field_hit_out = stack_alloc(C_POINTER_SIZE)
            if _instance_field_load(
                inst,
                PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE,
                field_hit_out,
            ) != 0:
                return null()
            field_hit = load_ptr(field_hit_out, 0)
            if ptr_is_null(field_hit) == 0:
                return field_hit
            # The FIELD outcome proves no data descriptor: a dict holding
            # the instance's fields answers next.
            fields_dict = _instance_fields_dict(inst, cls)
            if ptr_is_null(fields_dict) == 0:
                field_hit = _instance_fields_dict_load(fields_dict, cls, load_i64(entry, 16))
                if ptr_is_null(field_hit) == 0:
                    return field_hit
                if py_err_occurred() != 0:
                    return null()
            if field_fallback_rooted == 0:
                return _instance_missing_field_lookup(
                    inst, load_i64(entry, 16), 1 if generic == 0 else _INSTANCE_LOOKUP_GENERIC)
        if kind == _ATTR_RES_METHOD or kind == _ATTR_RES_CLASS_ATTR:
            # Neither outcome is a data descriptor: the instance's own dict
            # answers first. A probe that cannot decide (-1: a key whose
            # equality may run code) takes the full lookup below.
            own_status: int = 0
            own_dict = _instance_dict_of(inst, cls)
            if ptr_is_null(own_dict) == 0:
                own_slot = stack_alloc(C_POINTER_SIZE)
                store_ptr(own_slot, 0, null())
                own_status = pcc_dict_get_name_bytes(own_dict, name, strlen(name), own_slot)
                if own_status == 1:
                    return load_ptr(own_slot, 0)
            class_value = null()
            if own_status == 0:
                class_value = _attr_res_hold(entry)
            if ptr_is_null(class_value) == 0:
                if kind == _ATTR_RES_METHOD:
                    if ptr_is_null(out_self) == 0:
                        store_ptr(out_self, 0, inst)
                        return class_value
                    bound_value = py_instance_bind_method(class_value, inst, name)
                    py_decref(class_value)
                    return bound_value
                bound_value = _descriptor_call_get(class_value, inst, cls)
                if ptr_is_null(bound_value) == 0:
                    py_decref(class_value)
                    return bound_value
                if py_err_occurred() != 0:
                    py_decref(class_value)
                    return _descriptor_read_failed(inst, cls, name, slots, owned, generic)
                return class_value
        if kind == _ATTR_RES_ABSENT:
            return _instance_dict_attr(inst, cls, name)
        if kind == _ATTR_RES_MODULE_ABSENT:
            module_value = _instance_dict_attr(inst, cls, name)
            if ptr_is_null(module_value) == 0 or py_err_occurred() != 0:
                return module_value
            return _module_getattr(inst, name)
        if kind == _ATTR_RES_DATA_DESCRIPTOR:
            hit_descriptor = _attr_res_hold(entry)
            if ptr_is_null(hit_descriptor) == 0:
                got_hit = _descriptor_call_get(hit_descriptor, inst, cls)
                py_decref(hit_descriptor)
                if ptr_is_null(got_hit) == 0:
                    return got_hit
                if py_err_occurred() != 0:
                    return _descriptor_read_failed(inst, cls, name, slots, owned, generic)
    outcome_epoch: int = _class_attr_cache_epoch()
    if _cstr_is_dunder_class(name) != 0 and (
            _answers_dunder_class(cls) == 0 or pcc_class_object_overrides(cls, name) == 0):
        if ptr_is_null(cls) == 0:
            py_incref(cls)
        return cls
    if _cstr_is_dunder_dict(name) != 0:
        dyn = _instance_materialize_dict(inst)
        if ptr_is_null(dyn) == 0:
            py_incref(dyn)
        return dyn
    class_attr = _instance_lookup_hold(
        slots, owned, 1, _class_attr_lookup_in_mro(cls, name), 0,
    )
    if py_err_occurred() != 0:
        return null()
    class_attr_is_data: int = 0
    if ptr_is_null(class_attr) == 0:
        if _descriptor_is_data(class_attr):
            class_attr_is_data = 1
            if _attr_res_method_cacheable() != 0:
                _attr_res_store(
                    cls, name, _ATTR_RES_DATA_DESCRIPTOR,
                    ptr_to_int(class_attr), outcome_epoch,
                )
            got = _instance_lookup_descriptor(class_attr, inst, cls, slots, owned)
            if ptr_is_null(got) == 0:
                if field_fallback_rooted == 0:
                    py_decref(class_attr)
                return got
            if py_err_occurred() != 0:
                if field_fallback_rooted == 0:
                    py_decref(class_attr)
                return _descriptor_read_failed(inst, cls, name, slots, owned, generic)
    idx: int = _lookup_field_index(cls, name)
    if idx >= 0:
        # A data descriptor without __get__ leaves the read to the field, but
        # a store must still find it.
        if class_attr_is_data == 0:
            _attr_res_store(cls, name, _ATTR_RES_FIELD, idx, outcome_epoch)
        v_out = stack_alloc(C_POINTER_SIZE)
        if _instance_field_load(
            inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, v_out,
        ) != 0:
            if field_fallback_rooted == 0:
                py_decref(class_attr)
            return null()
        v = load_ptr(v_out, 0)
        if ptr_is_null(v) == 0:
            if field_fallback_rooted == 0:
                py_decref(class_attr)
            return v
    # A method or class-attribute outcome is what the class answers once the
    # instance's own dict lacks the name; a cache hit probes that dict first.
    method_cacheable: int = _attr_res_method_cacheable()
    if idx >= 0:
        # A later direct slot store must immediately shadow a callable class
        # default; a cached method outcome cannot observe that store.
        method_cacheable = 0
    dyn = _instance_dynamic_dict(inst, 0)
    if ptr_is_null(dyn) == 0:
        dyn = _instance_lookup_hold(slots, owned, 2, dyn, 1)
        attr_result = stack_alloc(C_POINTER_SIZE)
        store_ptr(attr_result, 0, null())
        name_length: int = strlen(name)
        attr_status: int = pcc_dict_get_name_bytes(dyn, name, name_length, attr_result)
        got = null()
        if attr_status == 1:
            got = load_ptr(attr_result, 0)
        elif attr_status < 0:
            # A custom equality callback must see the same fresh owned key.
            key = _instance_lookup_hold(slots, owned, 3, py_str_new(name, name_length), 0)
            if ptr_is_null(key) != 0:
                return _class_require_result(null(), cstr("py_str_new"),
                                             cstr("instance attribute key allocation failed"))
            got = py_dict_get(dyn, key)
            if field_fallback_rooted == 0:
                py_decref(key)
        if ptr_is_null(got) == 0:
            if ptr_is_null(class_attr) != 0 and idx < 0:
                _attr_res_store_dict_only(cls, name, outcome_epoch)
            elif method_cacheable != 0 and class_attr_is_data == 0:
                # This instance's dict shadows the class attribute; another
                # instance's lookup still reaches it after its own dict.
                _attr_res_store_class_outcome(cls, name, class_attr, outcome_epoch)
            if field_fallback_rooted == 0:
                py_decref(class_attr)
            return got
        if py_err_occurred() != 0:
            if field_fallback_rooted == 0:
                py_decref(class_attr)
            return null()
    if ptr_is_null(class_attr) == 0:
        if is_tagged_int(class_attr) == 0:
            if (load_i32(class_attr, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC
                    and _function_binds_instance(class_attr) != 0):
                if method_cacheable != 0:
                    _attr_res_store(
                        cls, name, _ATTR_RES_METHOD, ptr_to_int(class_attr),
                        outcome_epoch,
                    )
                if ptr_is_null(out_self) == 0:
                    # The class lookup already returned an owned function.
                    store_ptr(out_self, 0, inst)
                    return class_attr
                bound = py_instance_bind_method(class_attr, inst, name)
                if field_fallback_rooted == 0:
                    py_decref(class_attr)
                return bound
        if method_cacheable != 0 and class_attr_is_data == 0:
            _attr_res_store(
                cls, name, _ATTR_RES_CLASS_ATTR, ptr_to_int(class_attr),
                outcome_epoch,
            )
        got = _instance_lookup_descriptor(class_attr, inst, cls, slots, owned)
        if ptr_is_null(got) == 0:
            if field_fallback_rooted == 0:
                py_decref(class_attr)
            return got
        if py_err_occurred() != 0:
            if field_fallback_rooted == 0:
                py_decref(class_attr)
            return _descriptor_read_failed(inst, cls, name, slots, owned, generic)
        if field_fallback_rooted != 0:
            # The temporary frame owns the lookup reference until cleanup.
            py_incref(class_attr)
        return class_attr
    if ptr_is_null(cls) != 0:
        return null()
    hidden: int = 0
    if idx >= 0:
        hidden = _slot_hides(cls, name)
    method = null()
    if hidden == 0:
        method = _instance_lookup_hold(slots, owned, 4, _class_lookup_in_mro(cls, name), 1)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(method) == 0:
        # Method tables may hold raw entry points; only function objects are
        # recorded, so a cached method is always safe to call directly.
        managed = _ptr_can_have_header(method)
        if managed and load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
            if _function_binds_instance(method) == 0:
                py_incref(method)
                return method
            if method_cacheable != 0:
                _attr_res_store(
                    cls, name, _ATTR_RES_METHOD, ptr_to_int(method), outcome_epoch
                )
            if ptr_is_null(out_self) == 0:
                py_incref(method)
                store_ptr(out_self, 0, inst)
                return method
        # A native destructor has a void ABI and no Python method object.
        # It is private to finalization, even on an otherwise public type.
        if managed or _strs_eq(name, cstr("__del__")) == 0:
            return py_instance_bind_method(method, inst, name)
    # dict-subclass inherited method fallback (get / keys / values / items /
    # pop / setdefault / clear). User methods/attrs above win; this only fires
    # for names the user class did not define (PY_FLAG_CLASS_DICT_SUBCLASS).
    # Returns a bound native callable, or NULL -> fall through to __getattr__
    # / AttributeError.
    ds_flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (ds_flags & PY_FLAG_CLASS_DICT_SUBCLASS) != 0 and hidden == 0:
        dict_member = py_dict_namespace_member(name)
        if ptr_is_null(dict_member) == 0:
            if (load_i32(dict_member, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC
                    and _function_binds_instance(dict_member) != 0):
                # As a method that the class table above holds. dict's
                # namespace does not change.
                if method_cacheable != 0:
                    _attr_res_store(
                        cls, name, _ATTR_RES_METHOD, ptr_to_int(dict_member), outcome_epoch
                    )
                if ptr_is_null(out_self) == 0:
                    store_ptr(out_self, 0, inst)
                    return dict_member
            py_decref(dict_member)
        dm = py_dict_subclass_getattr(inst, name)
        if ptr_is_null(dm) == 0:
            return dm
        if py_err_occurred() != 0:
            return null()
    if (ds_flags & 16777216) != 0 and hidden == 0:
        # The builtin exception bases' members, in MRO order, before object's.
        exc_member = _builtin_mro_member(cls, name, 0)
        if ptr_is_null(exc_member) == 0:
            return _object_member_value(exc_member, inst, cls, name)
        if py_err_occurred() != 0:
            return null()
    if _object_member_name(name) != 0 and _mro_builtin_defines(cls, name) == 0:
        # object's members come before __getattr__, as CPython's normal
        # lookup finds them in ``object.__dict__``.
        member = _object_namespace_get(name)
        if ptr_is_null(member) == 0:
            return _object_member_value(member, inst, cls, name)
        if py_err_occurred() != 0:
            return null()
    if _strs_eq(name, cstr("__weakref__")) != 0:
        first_ref = py_weakref_first(inst)
        if ptr_is_null(first_ref) == 0 or py_err_occurred() != 0:
            return first_ref
    getattr_method = _instance_lookup_hold(
        slots, owned, 4, _class_lookup_in_mro(cls, cstr("__getattr__")), 1,
    )
    if py_err_occurred() != 0:
        return null()
    if generic != 0 and ptr_is_null(getattr_method) == 0:
        return null()
    if ptr_is_null(getattr_method) != 0:
        is_module: int = _class_is_module(cls)
        if (ds_flags & PY_FLAG_CLASS_DICT_SUBCLASS) == 0 and idx < 0:
            # No class attribute, field or method answered and the instance
            # dict (checked above) did not either.
            _attr_res_store(cls, name, _ATTR_RES_MODULE_ABSENT if is_module != 0 else _ATTR_RES_ABSENT,
                            0, outcome_epoch)
        if is_module != 0:
            return _module_getattr(inst, name)
        return null()
    key = _instance_lookup_hold(slots, owned, 5, py_str_new(name, strlen(name)), 0)
    if ptr_is_null(key) != 0:
        return null()
    # The method-table slot for a compiled __getattr__ holds a PY_TYPE_FUNC
    # object, not a raw code pointer; invoke it via py_obj_call in that case.
    # call_ptr2 alone treats the object as a code address and crashes.
    if _ptr_can_have_header(getattr_method):
        if load_i32(getattr_method, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
            prepend: int = _function_binds_instance(getattr_method)
            gargs = _instance_lookup_hold(slots, owned, 6, py_tuple_new(1 + prepend), 0)
            if ptr_is_null(gargs) != 0:
                _class_require_result(
                    null(),
                    cstr("py_tuple_new"),
                    cstr("class callback argument tuple allocation failed"),
                )
                if field_fallback_rooted == 0:
                    py_decref(key)
                return null()
            if prepend != 0:
                py_tuple_set_item(gargs, 0, inst)
                if py_err_occurred() != 0:
                    if field_fallback_rooted == 0:
                        py_decref(gargs)
                        py_decref(key)
                    return null()
            py_tuple_set_item(gargs, prepend, key)
            if py_err_occurred() != 0:
                if field_fallback_rooted == 0:
                    py_decref(gargs)
                    py_decref(key)
                return null()
            got = py_obj_call(getattr_method, gargs, null())
            _class_require_result(
                got,
                cstr("__getattr__"),
                cstr("class callback returned NULL without setting an exception"),
            )
            if field_fallback_rooted == 0:
                py_decref(gargs)
                py_decref(key)
            return got
    got = call_ptr2(getattr_method, inst, key)
    _class_require_result(
        got,
        cstr("__getattr__"),
        cstr("class callback returned NULL without setting an exception"),
    )
    if field_fallback_rooted == 0:
        py_decref(key)
    return got


@c_abi_export("py_instance_getattr")
def py_instance_getattr(inst, name):
    if not _ptr_is_instance(inst):
        return null()
    if ptr_is_null(name) != 0:
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    member: int = _builtin_member_code(cls, name)
    if member != 0:
        return _builtin_member(inst, cls, member)
    if _instance_exc_member(cls, name) != 0:
        return py_exc_state_attr(inst, name)
    if _no_getattribute_known(cls) != 0:
        epoch: int = _class_attr_cache_epoch()
        value = _instance_getattr_default(inst, cls, name)
        _attr_res_note_asked(cls, name, epoch)
        return value
    return _instance_getattr_uncached(inst, cls, name, null())


@c_abi_export("py_instance_getattr_for_call")
def py_instance_getattr_for_call(inst, name, out_self):
    if not _ptr_is_instance(inst):
        return null()
    if ptr_is_null(name) != 0:
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    member: int = _builtin_member_code(cls, name)
    if member != 0:
        return _builtin_member(inst, cls, member)
    if _instance_exc_member(cls, name) != 0:
        return py_exc_state_attr(inst, name)
    if _no_getattribute_known(cls) != 0:
        epoch: int = _class_attr_cache_epoch()
        value = _instance_getattr_default_body(inst, cls, name, null(), null(), out_self)
        _attr_res_note_asked(cls, name, epoch)
        return value
    return _instance_getattr_uncached(inst, cls, name, out_self)


def _instance_getattr_uncached(inst, cls, name, out_self):
    # Keep the hot ordinary getter's original entry shape. The two entry
    # points share the uncached hook check and all attribute precedence.
    getattribute_name = cstr("__getattribute__")
    probe_epoch: int = _class_attr_cache_epoch()
    getattribute_method = _class_lookup_in_mro(cls, getattribute_name)
    if ptr_is_null(getattribute_method) != 0:
        _no_getattribute_store(cls, probe_epoch)
    if ptr_is_null(getattribute_method) == 0:
        # Custom lookup can return any object, not necessarily a descriptor.
        return _instance_lookup_rooted(inst, -1, name, 2)
    value = _instance_getattr_default_body(inst, cls, name, null(), null(), out_self)
    _attr_res_note_asked(cls, name, probe_epoch)
    return value


def _instance_assign_dict(inst, cls, value) -> int:
    """`inst.__dict__ = value`: `value` becomes the instance dict, holding
    every attribute, the fixed fields included (Data model 3.3.2.1). A NULL
    `value` (`del inst.__dict__`) leaves the instance a fresh empty dict."""
    dyn_slot = _dynamic_attr_slot(inst)
    if ptr_is_null(dyn_slot) != 0:
        return -1
    if ptr_is_null(value) != 0:
        fresh = py_dict_new()
        if ptr_is_null(fresh) != 0:
            return -1
        rc: int = _instance_assign_dict(inst, cls, fresh)
        py_decref(fresh)
        return rc
    is_dict: int = 0
    if _ptr_can_have_header(value):
        if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_DICT:
            is_dict = 1
    if is_dict == 0:
        py_raise_owned(py_exc_new(3, cstr("__dict__ must be set to a dictionary")))
        return -1
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _SLOT_FIELDS_CLASS_FLAG) != 0:
        # The slots keep their values; the dict holds the other attributes.
        pcc_gc_store_field_ptr(inst, dyn_slot, value)
        return 0
    atomic_rmw_i32("or", value, PYOBJECTHEADER_FLAGS_OFFSET, _DICT_INSTANCE_FIELDS_FLAG, "release")
    pcc_gc_store_field_ptr(inst, dyn_slot, value)
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    i: int = 0
    while i < n_fields:
        offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + i * C_POINTER_SIZE
        if (ptr_is_null(pcc_gc_load_ptr(inst, ptr_add(inst, offset))) == 0
                and _field_is_base_slot(cls, i) == 0):
            if _instance_field_clear(inst, offset) < 0:
                return -1
        i = i + 1
    return 0


define_global_i32("pcc_reclass_inputs_map", -2)
define_global_i32("pcc_reclass_previous_map", 1)


def _mutable_instance_class(cls) -> int:
    """Exclude builtin layouts, whose trailing owners have separate contracts."""
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & (PY_FLAG_IMMORTAL | _EXCEPTION_SUBCLASS_CLASS_FLAG | PY_FLAG_CLASS_DICT_SUBCLASS
                 | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return 0
    if py_builtin_type_class_tag(cls) != -2:
        return 0
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 1
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        tag: int = py_builtin_type_class_tag(owner)
        if tag != -1 and tag != -2:
            return 0
        index = index + 1
    return 1


def _builtin_value_class(cls):
    """The builtin type (borrowed) whose value each instance of the program's
    class ``cls`` keeps in the owner after its fields, or NULL."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_IMMORTAL | _EXCEPTION_SUBCLASS_CLASS_FLAG | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return null()
    if py_builtin_type_class_tag(cls) != -2:
        return null()
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 1
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        tag: int = py_builtin_type_class_tag(owner)
        if tag != -1 and tag != -2:
            if (tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_SET
                    or tag == _FROZENSET_CLASS_TAG or tag == PY_TYPE_STR or tag == PY_TYPE_BYTES
                    or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
                    or tag == PY_TYPE_COMPLEX):
                return owner
            return null()
        index = index + 1
    return null()


def _reassignable_class(cls) -> bool:
    return _mutable_instance_class(cls) != 0 or ptr_is_null(_builtin_value_class(cls)) == 0


def _is_module_class(cls) -> bool:
    """Whether ``cls`` is the module type or derived from it."""
    module_class = int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))
    if ptr_is_null(module_class) != 0:
        return False
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET) - 1
    while index >= 0:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), module_class) != 0:
            return True
        index = index - 1
    return False


def _same_instance_layout(old, new) -> int:
    # GC traversal and deallocation derive their bounds from the current
    # class. Compare the complete physical layout before changing any owner.
    count: int = load_i32(old, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if (count < 0 or count != load_i32(new, PYCLASSOBJECT_N_FIELDS_OFFSET)
            or load_i32(old, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET) != load_i32(new, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET)):
        return 0
    # Two classes of one builtin type keep its value in the same owner. Every
    # other instance has only its fields and the dynamic owner.
    value_class = _builtin_value_class(old)
    if ptr_eq(value_class, _builtin_value_class(new)) == 0:
        return 0
    if ptr_is_null(value_class) != 0 and _instance_storage_slot_count(old) != count + 1:
        return 0
    difference: int = load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET) ^ load_i32(new, PYOBJECTHEADER_FLAGS_OFFSET)
    if (difference & (PY_FLAG_CLASS_SLOTS_ONLY | PY_FLAG_CLASS_DICT_SUBCLASS
                      | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS)) != 0:
        return 0
    if ((load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) == 0
            and (difference & _SLOT_FIELDS_CLASS_FLAG) != 0):
        return 0
    left = load_ptr(old, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    right = load_ptr(new, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    if count > 0 and (ptr_is_null(left) != 0 or ptr_is_null(right) != 0):
        return 0
    index: int = 0
    while index < count:
        offset: int = index * C_POINTER_SIZE
        if _strs_eq(load_ptr(left, offset), load_ptr(right, offset)) == 0:
            return 0
        index = index + 1
    return 1


def _instance_change_class_body(inputs, previous) -> int:
    new = load_ptr(inputs, C_POINTER_SIZE)
    if ptr_is_null(new) != 0:
        py_raise_owned(py_exc_new(3, cstr("can't delete __class__ attribute")))
        return -1
    if not _ptr_is_class(new):
        _object_typed_error(cstr("__class__ must be set to a class, not '"), new, cstr("' object"))
        return -1
    if _instance_field_load(load_ptr(inputs, 0), PYINSTANCEOBJECT_CLS_OFFSET, previous) != 0:
        return -1
    old = load_ptr(previous, 0)
    new = load_ptr(inputs, C_POINTER_SIZE)
    if (ptr_is_null(old) != 0
            or (not (_reassignable_class(old) and _reassignable_class(new))
                and not (_is_module_class(old) and _is_module_class(new)))):
        py_raise_owned(py_exc_new(3, cstr(
            "__class__ assignment only supported for mutable types or ModuleType subclasses")))
        return -1
    _class_seal_layout(load_ptr(inputs, C_POINTER_SIZE))
    if _same_instance_layout(load_ptr(previous, 0), load_ptr(inputs, C_POINTER_SIZE)) == 0:
        parts = stack_alloc(5 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("__class__ assignment: '"))
        store_ptr(parts, C_POINTER_SIZE, load_ptr(load_ptr(inputs, C_POINTER_SIZE), PYCLASSOBJECT_NAME_OFFSET))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' object layout differs from '"))
        store_ptr(parts, 3 * C_POINTER_SIZE, load_ptr(load_ptr(previous, 0), PYCLASSOBJECT_NAME_OFFSET))
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr("'"))
        _super_raise_message(3, parts, 5)
        return -1
    # Keep the allocation tag. The runtime reads the Python type, methods,
    # attribute cache keys and finalizer from the instance's class owner.
    inst = load_ptr(inputs, 0)
    pcc_gc_store_field_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET), load_ptr(inputs, C_POINTER_SIZE))
    # The instance may be the attribute of a class, and a descriptor from now on.
    _bump_class_attr_cache_epoch()
    return 0


def _instance_change_class(inst, value) -> int:
    inputs = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(inputs, 0, inst)
    store_ptr(inputs, C_POINTER_SIZE, value)
    pcc_gc_frame_enter(global_addr("pcc_reclass_inputs_map"), inputs)
    previous = stack_alloc(C_POINTER_SIZE)
    store_ptr(previous, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_reclass_previous_map"), previous)
    status: int = _instance_change_class_body(inputs, previous)
    py_cleanup_one_root_preserving_exception(previous)
    pcc_gc_frame_leave(previous)
    pcc_gc_frame_leave(inputs)
    return status


@c_abi_export("py_instance_setattr")
def py_instance_setattr(inst, name, value) -> int:
    if not _ptr_is_instance(inst):
        return -1
    if ptr_is_null(name) != 0:
        return -1
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if _instance_exc_member(cls, name) != 0:
        return py_exc_state_setattr(inst, name, value)
    # A FIELD outcome proves no data descriptor shadows the field, so the
    # store goes straight to its slot, as the full walk below would decide.
    entry = _attr_res_find_any(cls, name)
    if ptr_is_null(entry) == 0 and load_i32(entry, 12) == _ATTR_RES_DATA_DESCRIPTOR:
        known = _attr_res_hold(entry)
        if ptr_is_null(known) == 0:
            stored: int = _descriptor_call_set(known, inst, value)
            py_decref(known)
            return stored
    if ptr_is_null(entry) == 0 and load_i32(entry, 12) == _ATTR_RES_FIELD:
        fields_dict = _instance_fields_dict(inst, cls)
        if ptr_is_null(fields_dict) == 0:
            return _instance_moved_field_store(inst, fields_dict, cls, load_i64(entry, 16), value)
        pcc_gc_store_field_ptr(
            inst,
            ptr_add(
                inst,
                PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE,
            ),
            value,
        )
        return 0
    if _cstr_is_dunder_dict(name) != 0:
        return _instance_assign_dict(inst, cls, value)
    outcome_epoch: int = _class_attr_cache_epoch()
    class_attr = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(class_attr) == 0:
        # A property is a data descriptor whether or not it has a setter, and
        # an object with only __delete__ is one that refuses the store.
        if _descriptor_is_data(class_attr):
            if _attr_res_method_cacheable() != 0 and _cstr_is_dunder_class(name) == 0:
                # As the read path records it.
                _attr_res_store(cls, name, _ATTR_RES_DATA_DESCRIPTOR, ptr_to_int(class_attr), outcome_epoch)
            rc: int = _descriptor_call_set(class_attr, inst, value)
            py_decref(class_attr)
            return rc
        py_decref(class_attr)
    if _cstr_is_dunder_class(name) != 0:
        return _instance_change_class(inst, value)
    idx: int = _lookup_field_index(cls, name)
    if idx >= 0:
        n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
        if idx >= n_fields:
            return -1
        # The class has no data descriptor of this name: the same outcome the
        # read path records for this field.
        _attr_res_store(cls, name, _ATTR_RES_FIELD, idx, outcome_epoch)
        fields_dict = _instance_fields_dict(inst, cls)
        if ptr_is_null(fields_dict) == 0:
            return _instance_moved_field_store(inst, fields_dict, cls, idx, value)
        fields_base = ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET)
        pcc_gc_store_field_ptr(
            inst,
            ptr_add(fields_base, idx * C_POINTER_SIZE),
            value,
        )
        return 0
    if ptr_is_null(value) != 0:
        return -1
    dyn = _instance_dynamic_dict(inst, 1)
    if ptr_is_null(dyn) != 0:
        return -1
    if ptr_eq(cls, int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))) != 0 and py_annotations_name(name) != 0:
        return py_annotations_store(dyn, name, value, 0)
    # The one str that stands for the name, as a site expects (_own_place_note).
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) == 0:
        py_dict_set(dyn, key, value)
        return 0
    key = py_str_new(name, strlen(name))
    py_dict_set(dyn, key, value)
    py_decref(key)
    return 0


@c_abi_export("py_instance_delattr")
def py_instance_delattr(inst, name) -> int:
    if not _ptr_is_instance(inst):
        return -1
    if ptr_is_null(name) != 0:
        return -1
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if _cstr_is_dunder_dict(name) != 0:
        return _instance_assign_dict(inst, cls, null())
    if _instance_exc_member(cls, name) != 0:
        return py_exc_state_setattr(inst, name, null())
    class_attr = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(class_attr) == 0:
        if _descriptor_is_data(class_attr):
            rc: int = _descriptor_call_delete(class_attr, inst)
            py_decref(class_attr)
            return rc
        py_decref(class_attr)
    if _cstr_is_dunder_class(name) != 0:
        return _instance_change_class(inst, null())
    idx: int = _lookup_field_index(cls, name)
    if idx >= 0:
        n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
        if idx >= n_fields:
            return -1
        fields_dict = _instance_fields_dict(inst, cls)
        if ptr_is_null(fields_dict) == 0:
            return _instance_moved_field_store(inst, fields_dict, cls, idx, null())
        if _instance_field_clear(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE) != 1:
            # An unset __slots__ slot: its member descriptor's AttributeError
            # carries the bare name. py_obj_delattr words any other miss.
            flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
            if (flags & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) != 0:
                py_raise_owned(py_exc_new(6, name))
            return -1
        return 0
    dyn = _instance_dynamic_dict(inst, 0)
    if ptr_is_null(dyn) != 0:
        return -1
    if ptr_eq(cls, int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))) != 0 and py_annotations_name(name) != 0:
        return py_annotations_store(dyn, name, null(), 0)
    key = py_str_new(name, strlen(name))
    rc: int = py_dict_del(dyn, key)
    py_decref(key)
    return rc


define_global_i32("pcc_store_hook_roots_map", 3)


def _run_store_hook(receiver, cls, name, value, which: int) -> int:
    """Call the ``__setattr__`` (or ``__delattr__``) that ``cls``, the type of
    ``receiver``, selects: 0 when it ran, -1 with an exception, 1 when there
    is none and object's own rule applies."""
    entry = _class_special_selection(cls, which)
    if ptr_is_null(entry) == 0 and load_i32(entry, 12) == _SELECTS_NOTHING:
        return 1
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) == 0:
        py_incref(key)
    else:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return -1
    count: int = 1 if which == _SPECIAL_DELATTR else 2
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    result = null()
    if ptr_is_null(entry) == 0 and load_i32(entry, 12) == _SELECTS_FUNCTION and py_err_occurred() == 0:
        values = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(values, 0, key)
        store_ptr(values, C_POINTER_SIZE, value)
        sources = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(sources, 0, values)
        store_ptr(sources, C_POINTER_SIZE, ptr_add(values, C_POINTER_SIZE))
        function = load_ptr(entry, 16)
        py_incref(function)
        result = py_func_try_vector_call_method_roots(function, receiver, sources, count, handled)
        py_decref(function)
    if load_i64(handled, 0) != 0:
        py_decref(key)
        if ptr_is_null(result) != 0:
            return -1
        py_decref(result)
        return 0
    slots = stack_alloc(3 * C_POINTER_SIZE)
    memset(slots, 0, 3 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_store_hook_roots_map"), slots)
    pcc_gc_store_root(slots, receiver)
    args = py_tuple_new(count)
    store_ptr(slots, C_POINTER_SIZE, args)
    status: int = -1
    if ptr_is_null(args) == 0:
        py_tuple_set_item(args, 0, key)
        if count == 2:
            py_tuple_set_item(args, 1, value)
        status = py_obj_special_call_slots(
            slots, _special_method_name(which), ptr_add(slots, C_POINTER_SIZE), null(),
            ptr_add(slots, 2 * C_POINTER_SIZE), handled,
        )
        if status == 0 and load_i64(handled, 0) == 0:
            status = 1
    py_decref(key)
    index: int = 0
    while index < 3:
        py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    pcc_gc_frame_leave(slots)
    return -1 if status < 0 else status


@c_abi_export("py_obj_run_store_hook")
def py_obj_run_store_hook(o, name, value, delete: int) -> int:
    """``o.name = value`` (``del o.name`` when ``delete``) for an instance or
    a class: call the ``__setattr__`` or ``__delattr__`` of its type. 0 when
    it ran, -1 with an exception, 1 when the type has none."""
    cls = null()
    if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
        cls = _metaclass(o)
        if ptr_is_null(cls) != 0:
            return 1
    else:
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if _class_may_hook_stores(cls) == 0:
        return 1
    return _run_store_hook(o, cls, name, value, _SPECIAL_SETATTR if delete == 0 else _SPECIAL_DELATTR)


# dataclasses.FrozenInstanceError: one class for the runtime, which raises it,
# and for the dataclasses module, which exports it.
define_global_ptr_null("pcc_frozen_instance_error")
define_global_i32("pcc_frozen_instance_error_registered", 0)


@c_abi_export("py_frozen_instance_error_class")
def py_frozen_instance_error_class():
    """``dataclasses.FrozenInstanceError``, a NEW reference, or NULL with an
    exception."""
    published = pcc_gc_load_ptr(null(), global_addr("pcc_frozen_instance_error"))
    if ptr_is_null(published) != 0:
        base = py_exc_builtin_class(6)  # AttributeError
        if ptr_is_null(base) != 0:
            return null()
        bases = stack_alloc(C_POINTER_SIZE)
        store_ptr(bases, 0, base)
        made = py_class_new(cstr("FrozenInstanceError"), bases, 1, null(), 0)
        if ptr_is_null(made) != 0:
            return null()
        py_class_mark_exception_subclass(made)
        module = py_str_new(cstr("dataclasses"), 11)
        py_class_setattr_raw(made, cstr("__module__"), module)
        py_decref(module)
        mutex = _object_namespace_mutex()
        if ptr_is_null(mutex) != 0 or pcc_mutex_lock(mutex) != 0:
            py_decref(made)
            return _class_require_result(null(), cstr("FrozenInstanceError"),
                                         cstr("exception class lock failed"))
        # Another thread may have published its own in the meantime.
        published = pcc_gc_load_ptr(null(), global_addr("pcc_frozen_instance_error"))
        if ptr_is_null(published) != 0:
            if load_i32(global_addr("pcc_frozen_instance_error_registered"), 0) == 0:
                pcc_gc_scheduler_root_register_handle(global_addr("pcc_frozen_instance_error"))
                store_i32(global_addr("pcc_frozen_instance_error_registered"), 0, 1)
            pcc_gc_store_root(global_addr("pcc_frozen_instance_error"), made)
            published = made
        pcc_mutex_unlock(mutex)
        py_incref(published)
        py_decref(made)
        return published
    py_incref(published)
    return published


def _builtin_type_name_part(cls, module: int):
    """A NEW str: a builtin type's ``__module__`` (``module`` 1) or
    ``__qualname__``. CPython splits a static type's tp_name at its last
    dot ("sys.flags" is flags in sys); a name with no dot is in builtins."""
    type_name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    if ptr_is_null(type_name) != 0:
        return null()
    length: int = strlen(type_name)
    dot: int = length - 1
    while dot >= 0 and (load_i8(type_name, dot) & 0xFF) != 46:
        dot = dot - 1
    if module != 0:
        if dot < 0:
            return py_str_new(cstr("builtins"), 8)
        return py_str_new(type_name, dot)
    return py_str_new(ptr_add(type_name, dot + 1), length - dot - 1)


def _mro_builtin_defines(cls, name) -> int:
    """Whether a builtin base of ``cls`` defines ``name`` in CPython."""
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    defined: int = 0
    i: int = 0
    while defined == 0 and i < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, i * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            table = _builtin_base_names(m)
            if ptr_is_null(table) == 0 and _names_contain(table, name) != 0:
                defined = 1
        i = i + 1
    return defined


def _object_member_value(member, receiver, cls, name):
    """Bind object's ``member`` (NEW, consumed) as attribute access does."""
    if ptr_is_null(member) != 0 or is_tagged_int(member) != 0:
        return member
    tag: int = load_i32(member, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FUNC:
        if ptr_is_null(receiver) != 0:
            return member
        bound = py_instance_bind_method(member, receiver, name)
        py_decref(member)
        return bound
    if tag == PY_TYPE_CLASSMETHOD or tag == PY_TYPE_STATICMETHOD:
        got = _descriptor_call_get(member, receiver, cls)
        py_decref(member)
        return got
    return member


def _abstract_names(abstracts):
    """The sorted names, NEW. A singleton frozenset is already ordered."""
    if (is_tagged_int(abstracts) == 0 and load_i32(abstracts, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_SET
            and (load_i32(abstracts, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_SET_FROZEN) != 0
            and py_set_len(abstracts) == 1):
        return py_set_items(abstracts)
    slots = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(slots, 0, abstracts)
    store_ptr(slots, C_POINTER_SIZE, null())
    status: int = py_obj_sorted_slots(slots, null(), null(), 0, ptr_add(slots, C_POINTER_SIZE))
    names = load_ptr(slots, C_POINTER_SIZE)
    if status != 0:
        if ptr_is_null(names) == 0:
            py_decref(names)
        return null()
    return names


def _abstract_message(cls, joined, count: int):
    """Build the TypeError in one pass, including any NUL in the names."""
    prefix = _abc_text(cstr("Can't instantiate abstract class "))
    name = _abc_text(load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
    if count > 1:
        detail = _abc_text(cstr(" without an implementation for abstract methods '"))
    else:
        detail = _abc_text(cstr(" without an implementation for abstract method '"))
    quote = _abc_text(cstr("'"))
    message = null()
    if (ptr_is_null(prefix) == 0 and ptr_is_null(name) == 0
            and ptr_is_null(detail) == 0 and ptr_is_null(quote) == 0):
        message = py_str_concat_parts(prefix, name, detail, joined, quote, null())
    py_decref(quote)
    py_decref(detail)
    py_decref(name)
    py_decref(prefix)
    return message


def _abc_refuse_instantiation(cls):
    """object.__new__ on an abstract class (CPython object_new): TypeError
    naming the sorted abstract methods. Returns null."""
    attrs = py_class_attrs_dict(cls, 0)
    abstracts = null()
    if ptr_is_null(attrs) == 0:
        key = _abc_text(cstr("__abstractmethods__"))
        if ptr_is_null(key) == 0:
            abstracts = py_dict_get(attrs, key)
            py_decref(key)
    if ptr_is_null(abstracts) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(6, cstr("__abstractmethods__")))
        return null()
    names = _abstract_names(abstracts)
    py_decref(abstracts)
    if ptr_is_null(names) != 0:
        return null()
    count: int = py_list_len(names)
    separator = _abc_text(cstr("', '"))
    joined = null()
    if ptr_is_null(separator) == 0:
        joined = py_str_join(separator, names)
        py_decref(separator)
    py_decref(names)
    message = null()
    if ptr_is_null(joined) == 0:
        message = _abstract_message(cls, joined, count)
        py_decref(joined)
    if ptr_is_null(message) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("abstract class message: out of memory")))
        return null()
    py_raise_owned(py_exc_new_with_value(3, message))
    py_decref(message)
    return null()


def _str_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # The ordinary native binder resolved cls, *args and **kwargs. args is
    # leased by that binder throughout the raw constructor call.
    return py_str_subclass_new(
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET),
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE),
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET + 2 * C_POINTER_SIZE),
    )


def _class_is_module(cls) -> int:
    if ptr_is_null(int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))) != 0:
        return 0
    pcc_py_gc_minor_graph_lock()
    found: int = _class_is_module_locked(cls)
    pcc_py_gc_minor_graph_unlock()
    return found


def _module_getattr_body(slots, tokens, name, output) -> int:
    module = load_ptr(slots, _MODULE_GETATTR_MODULE * C_POINTER_SIZE)
    cls = pcc_gc_load_ptr(module, ptr_add(module, PYINSTANCEOBJECT_CLS_OFFSET))
    hook = ptr_add(slots, _MODULE_GETATTR_HOOK * C_POINTER_SIZE)
    store_ptr(hook, 0, _instance_dict_attr(module, cls, cstr("__getattr__")))
    if _special_adopt(slots, tokens, _MODULE_GETATTR_HOOK) != 0 or py_err_occurred() != 0:
        return -1
    if ptr_is_null(load_ptr(hook, 0)) != 0:
        return 0
    key = ptr_add(slots, _MODULE_GETATTR_NAME * C_POINTER_SIZE)
    store_ptr(key, 0, py_str_new(name, strlen(name)))
    if _dir_adopt(slots, tokens, _MODULE_GETATTR_NAME) != 0:
        return -1
    if _special_tuple_new(slots, tokens, _MODULE_GETATTR_ARGS, 1) != 0:
        return -1
    args = ptr_add(slots, _MODULE_GETATTR_ARGS * C_POINTER_SIZE)
    py_tuple_set_item(load_ptr(args, 0), 0, load_ptr(key, 0))
    if py_err_occurred() != 0:
        return -1
    return py_obj_call_slots(hook, args, null(), output)


def _module_getattr(module, name):
    """The result of the module's own ``__getattr__(name)`` (PEP 562), NEW.

    NULL without an exception when its namespace has no such function. The
    function belongs to the namespace, so it does not receive the module."""
    if py_annotations_name(name) != 0:
        cls = pcc_gc_load_ptr(module, ptr_add(module, PYINSTANCEOBJECT_CLS_OFFSET))
        return py_annotations_missing(_instance_dict_of(module, cls), name)
    if py_import_attributes_missing(name) != 0:
        cls = pcc_gc_load_ptr(module, ptr_add(module, PYINSTANCEOBJECT_CLS_OFFSET))
        found = _instance_dict_attr(module, cls, name)
        if ptr_is_null(found) == 0 or py_err_occurred() != 0:
            return found
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, module)
    pcc_gc_frame_enter(global_addr("pcc_module_getattr_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_module_getattr_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _MODULE_GETATTR_MODULE, borrowed, 1)
        if status == 0:
            status = _module_getattr_body(slots, tokens, name, output)
    if status != 0:
        _special_error(cstr("module __getattr__ failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


def _new_unsafe_error(owner, cls, other) -> c_ptr:
    """CPython's error for ``owner.__new__(cls)`` when only the allocator of
    ``other`` can make a ``cls``."""
    parts = stack_alloc(6 * C_POINTER_SIZE)
    store_ptr(parts, 0, load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET))
    store_ptr(parts, C_POINTER_SIZE, cstr(".__new__("))
    store_ptr(parts, 2 * C_POINTER_SIZE, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
    store_ptr(parts, 3 * C_POINTER_SIZE, cstr(") is not safe, use "))
    store_ptr(parts, 4 * C_POINTER_SIZE, load_ptr(other, PYCLASSOBJECT_NAME_OFFSET))
    store_ptr(parts, 5 * C_POINTER_SIZE, cstr(".__new__()"))
    return _super_raise_message(3, parts, 6)


def _indexed_field_lookup(field_names, n_fields: int, name) -> int:
    metadata = ptr_add(field_names, n_fields * C_POINTER_SIZE)
    mask: int = load_i32(metadata, 0)
    table = ptr_add(metadata, 8)
    signature_out = stack_alloc(8)
    _method_name_signature(name, signature_out)
    signature: int = load_i32(signature_out, 0) & 0xFFFFFFFF
    bucket: int = signature & mask
    while True:
        ordinal: int = load_i32(table, bucket * 8 + 4)
        if ordinal == 0:
            return -1
        stored_hash: int = load_i32(table, bucket * 8) & 0xFFFFFFFF
        if signature == stored_hash:
            # Ascending insertion preserves the original first-match rule.
            candidate = load_ptr(field_names, (ordinal - 1) * C_POINTER_SIZE)
            if _strs_eq(candidate, name) != 0:
                return ordinal - 1
        bucket = (bucket + 1) & mask
