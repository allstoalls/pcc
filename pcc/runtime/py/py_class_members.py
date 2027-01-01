"""The native members of object, the exceptions, dict, list and set; super().

Split off py_class.py, which holds the class objects and the lookup of
instance attributes. Private helpers of one part that another part calls
have a ``pcc_class_*`` symbol; no other module calls those.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void, c_bool
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_FLAG_CLASS_SLOTS_ONLY,
    PY_TYPE_NONE,
    PYBYTEARRAYOBJECT_CAPACITY_OFFSET,
    PYBYTEARRAYOBJECT_DATA_OFFSET,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PYDICTOBJECT_CAPACITY_OFFSET,
    PYDICTOBJECT_SIZE,
    DICTENTRY_SIZE,
    PYINTOBJECT_DIGITS_OFFSET,
    PYINTOBJECT_NDIGITS_OFFSET,
    PYLISTOBJECT_CAPACITY_OFFSET,
    PYLISTOBJECT_SIZE,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PYTUPLEOBJECT_SIZE,
    C_POINTER_SIZE,
    PYCLASSOBJECT_ATTRS_OFFSET,
    PYCLASSOBJECT_BASES_OFFSET,
    PYCLASSOBJECT_FIELD_NAMES_OFFSET,
    PYCLASSOBJECT_INSTANCE_SIZE_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYCLASSOBJECT_N_BASES_OFFSET,
    PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
    PYINSTANCEOBJECT_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_IMMORTAL,
    PYPROPERTYOBJECT_FGET_OFFSET,
    PYSTATICMETHODOBJECT_FUNC_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_DICT,
    PY_TYPE_EXC,
    PY_TYPE_FUNC,
    PY_TYPE_INSTANCE,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)
from pcc.unsafe import (
    atomic_cas_i64,
    unsigned_div_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_load_i32,
    cstr,
    define_global_i32,
    free,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    int_to_ptr,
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
    store_ptr,
    strlen,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_default = extern("py_obj_call_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
py_dict_view_new = extern("py_dict_view_new", (c_ptr, c_int64), c_ptr)
py_func_new_bound = extern(
    "py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
pcc_dict_get_name_bytes = extern("pcc_dict_get_name_bytes", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_items = extern("py_dict_items", (c_ptr,), c_ptr)
py_dict_storage_slots = extern("py_dict_storage_slots", (c_ptr, c_ptr), c_int64)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_dict_update_object = extern("py_dict_update_object", (c_ptr, c_ptr), c_int64)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int32)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_raise_argument_error = extern("py_raise_argument_error", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
py_list_getitem = extern("py_list_getitem", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)

# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_obj_call_context_is_deferred = extern("py_obj_call_context_is_deferred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_set_update = extern("py_set_update", (c_ptr, c_ptr), c_void)
py_set_call_method_slots = extern(
    "py_set_call_method_slots", (c_ptr, c_int64, c_ptr, c_ptr, c_ptr), c_int64,
)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_exc_builtin_class_if_made = extern("py_exc_builtin_class_if_made", (c_int64,), c_ptr)
py_exc_init = extern("py_exc_init", (c_ptr, c_int64, c_ptr, c_ptr), c_int64)
py_exc_family_str = extern("py_exc_family_str", (c_ptr, c_int64), c_ptr)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_os_error_get_field = extern("py_os_error_get_field", (c_ptr, c_int64), c_ptr)
py_exc_state_setattr = extern("py_exc_state_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_capi_exception_type = extern("pcc_capi_exception_type", (c_ptr,), c_ptr)
pcc_capi_exception_class_below = extern("pcc_capi_exception_class_below", (c_ptr,), c_ptr)
pcc_gc_store_field_ptr_if_empty = extern(
    "pcc_gc_store_field_ptr_if_empty", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_cached_name_key = extern("pcc_cached_name_key", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_obj_generic_setattr = extern("py_obj_generic_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_generic_delattr = extern("py_obj_generic_delattr", (c_ptr, c_ptr), c_int64)
py_obj_default_repr = extern("py_obj_default_repr", (c_ptr,), c_ptr)
py_exc_family_repr = extern("py_exc_family_repr", (c_ptr, c_int64), c_ptr)
py_dict_subclass_storage = extern("py_dict_subclass_storage", (c_ptr, c_int64), c_ptr)
py_dict_subclass_getitem = extern("py_dict_subclass_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_getitem = extern("py_dict_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_get_default = extern("py_dict_get_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_dict_popitem = extern("py_dict_popitem", (c_ptr,), c_ptr)
py_dict_take = extern("py_dict_take", (c_ptr, c_ptr), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_obj_assign_subscript = extern("py_obj_assign_subscript", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_delete_subscript = extern("py_obj_delete_subscript", (c_ptr, c_ptr), c_int64)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_obj_identity_hash = extern("py_obj_identity_hash", (c_ptr,), c_int64)
py_obj_getattr_default = extern("py_obj_getattr_default", (c_ptr, c_ptr), c_ptr)
PyObject_GenericSetAttr = extern("PyObject_GenericSetAttr", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_super_start = extern("pcc_capi_super_start", (c_ptr, c_ptr), c_ptr)
pcc_capi_super_getattr = extern("pcc_capi_super_getattr", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)
pcc_capi_type_native_base_issubclass = extern("pcc_capi_type_native_base_issubclass", (c_ptr, c_ptr), c_int64)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_class_abort_definition_slots = extern("pcc_class_abort_definition_slots", (c_ptr,), c_void)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_fromkeys = extern("py_dict_fromkeys", (c_ptr, c_ptr), c_ptr)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
py_obj_isinstance_real = extern("py_obj_isinstance_real", (c_ptr, c_ptr), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_reversed = extern("py_obj_reversed", (c_ptr,), c_ptr)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_sequence_repeat_in_place = extern("py_sequence_repeat_in_place", (c_ptr, c_ptr, c_int64), c_int64)
py_sequence_times = extern("py_sequence_times", (c_ptr, c_ptr), c_ptr)
py_obj_or = extern("py_obj_or", (c_ptr, c_ptr), c_ptr)
py_obj_and = extern("py_obj_and", (c_ptr, c_ptr), c_ptr)
py_obj_sub = extern("py_obj_sub", (c_ptr, c_ptr), c_ptr)
py_obj_xor = extern("py_obj_xor", (c_ptr, c_ptr), c_ptr)
py_obj_inplace_op = extern("py_obj_inplace_op", (c_ptr, c_ptr, c_int64), c_ptr)
py_set_new = extern("py_set_new", (), c_ptr)
py_frozenset_new = extern("py_frozenset_new", (), c_ptr)
py_frozenset_hash = extern("py_frozenset_hash", (c_ptr,), c_int64)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
_class_mro_holds = extern("pcc_class_mro_holds", (c_ptr, c_ptr), c_int64)
py_set_clear = extern("py_set_clear", (c_ptr,), c_void)

pcc_inherited_initializer_note = extern("pcc_inherited_initializer_note", (c_ptr, c_int64), c_int64)
pcc_inherited_members_note = extern("pcc_inherited_members_note", (c_ptr, c_int64), c_int64)
# list.sort through a method object (defined below), called with raw slots.
_list_sort_call_abi = extern("py_list_sort_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)

# Helpers of the other py_class modules.
_class_require_result = extern("pcc_class_require_result", (c_ptr, c_ptr, c_ptr), c_ptr)
_object_root = extern("pcc_class_object_root", (), c_ptr)
_ptr_can_have_header = extern("pcc_class_ptr_can_have_header", (c_ptr,), c_bool)
_ptr_is_class_of_validated_instance = extern("pcc_class_ptr_is_class_of_validated_instance", (c_ptr,), c_bool)
_ptr_is_class = extern("pcc_class_ptr_is_class", (c_ptr,), c_bool)
_ptr_is_instance = extern("pcc_class_ptr_is_instance", (c_ptr,), c_bool)
_strs_eq = extern("pcc_class_strs_eq", (c_ptr, c_ptr), c_int64)
_dict_defines = extern("pcc_class_dict_defines", (c_ptr,), c_int64)
_exception_answers = extern("pcc_class_exception_answers", (c_ptr, c_ptr), c_int64)
_class_lookup_in_mro = extern("pcc_class_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
_lookup_field_index = extern("pcc_class_lookup_field_index", (c_ptr, c_ptr), c_ptr)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_class_new_override = extern("py_class_new_override", (c_ptr,), c_ptr)
pcc_class_is_builtin_exception = extern("pcc_class_is_builtin_exception", (c_ptr,), c_int64)
py_classmethod_new = extern("py_classmethod_new", (c_ptr,), c_ptr)
py_generic_alias_new = extern("py_generic_alias_new", (c_ptr, c_ptr), c_ptr)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
_function_binds_instance = extern("pcc_class_function_binds_instance", (c_ptr,), c_int64)
_class_reserve_payload = extern("pcc_class_reserve_payload", (c_ptr,), c_int64)
_instance_builtin_payload_slot = extern("pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
_field_name_key = extern("pcc_class_field_name_key", (c_ptr, c_int64), c_ptr)
py_obj_vars = extern("py_obj_vars", (c_ptr,), c_ptr)
_class_attr_lookup_in_mro = extern("pcc_class_attr_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
_own_method = extern("pcc_class_own_method", (c_ptr, c_ptr), c_ptr)
_descriptor_call_get = extern("pcc_class_descriptor_call_get", (c_ptr, c_ptr, c_ptr), c_ptr)
_metaclass = extern("pcc_class_metaclass", (c_ptr,), c_ptr)
_object_member_captures = extern("pcc_class_object_member_captures", (c_ptr,), c_ptr)
_object_new_cached = extern("pcc_class_object_new_cached", (c_ptr,), c_ptr)
_class_qualname = extern("pcc_class_qualname", (c_ptr,), c_ptr)
py_class_getattr = extern("py_class_getattr", (c_ptr, c_ptr), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
_class_method_alias_index = extern("pcc_class_method_alias_index", (c_ptr, c_ptr), c_int64)
py_class_setattr = extern("py_class_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_class_delattr = extern("py_class_delattr", (c_ptr, c_ptr), c_int64)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)
py_instance_load_stored_field = extern(
    "py_instance_load_stored_field", (c_ptr, c_int64, c_ptr), c_int64
)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_frozen_instance_error_class = extern("py_frozen_instance_error_class", (), c_ptr)
_special_open = extern("pcc_class_special_open", (c_ptr, c_ptr, c_ptr), c_int64)
_special_error = extern("pcc_class_special_error", (c_ptr,), c_int64)
_special_copy = extern("pcc_class_special_copy", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
_special_adopt = extern("pcc_class_special_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_special_drop = extern("pcc_class_special_drop", (c_ptr, c_ptr, c_int64), c_void)
_special_close = extern("pcc_class_special_close", (c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_void)
_special_native_instance = extern("pcc_class_special_native_instance", (c_ptr,), c_bool)
_special_method_name = extern("pcc_class_special_method_name", (c_int64,), c_ptr)
py_class_write_namespace_key_slots = extern("py_class_write_namespace_key_slots", (c_ptr, c_ptr, c_ptr), c_int64)
_dir_default_names = extern("pcc_class_dir_default_names", (c_ptr, c_ptr), c_int64)
_super_new_prepare = extern("pcc_class_super_new_prepare", (c_ptr,), c_void)
pcc_attribute_error_context = extern("pcc_attribute_error_context", (c_ptr, c_ptr), c_void)
pcc_class_slot_member = extern("pcc_class_slot_member", (c_ptr, c_ptr), c_ptr)
pcc_descriptor_owned = extern("pcc_descriptor_owned", (c_ptr, c_int64), c_ptr)
pcc_descriptor_is_attribute = extern("pcc_descriptor_is_attribute", (c_ptr,), c_int64)
pcc_descriptor_namespace_fill = extern("pcc_descriptor_namespace_fill", (c_ptr, c_int64, c_ptr), c_int64)
pcc_descriptor_namespace_names = extern("pcc_descriptor_namespace_names", (c_int64,), c_ptr)

# As in the other py_class modules (tests/python/test_py_class_modules.py).
_SLOT_FIELDS_CLASS_FLAG = 134217728
# frozenset's py_builtin_type_class_tag: a set object, it has no tag of its own.
_FROZENSET_CLASS_TAG = -6
# property's native namespace; staticmethod's and classmethod's follow it.
_DESCRIPTOR_NAMESPACE = 14
# Those of UnicodeDecodeError, UnicodeEncodeError and UnicodeTranslateError.
_UNICODE_ERROR_NAMESPACE = 18
_SPECIAL_SETATTR = 13
_SPECIAL_DELATTR = 14
_DIR_SOURCE = 1
_DIR_NAMES = 4
_DIR_FRAME_COUNT = 14


def _raise_frozen_instance(head, name) -> None:
    """FrozenInstanceError(f"{head} {name!r}")."""
    error_class = py_frozen_instance_error_class()
    if ptr_is_null(error_class) != 0:
        return
    head_length: int = strlen(head)
    name_length: int = strlen(name)
    buffer = malloc(head_length + name_length + 4)
    if ptr_is_null(buffer) == 0:
        position: int = _super_append(buffer, 0, head)
        position = _super_append(buffer, position, cstr(" '"))
        position = _super_append(buffer, position, name)
        position = _super_append(buffer, position, cstr("'"))
        store_i8(buffer, position, 0)
        message = py_str_new(buffer, position)
        free(buffer)
        args = py_tuple_new(1)
        if ptr_is_null(args) == 0 and ptr_is_null(message) == 0:
            py_tuple_set_item(args, 0, message)
            error = py_obj_call(error_class, args, null())
            if ptr_is_null(error) == 0:
                py_raise_owned(error)
        if ptr_is_null(args) == 0:
            py_decref(args)
        if ptr_is_null(message) == 0:
            py_decref(message)
    py_decref(error_class)


def _frozen_store(captures, args, which: int):
    """The generated ``__setattr__`` or ``__delattr__`` of a frozen dataclass
    (Lib/dataclasses.py, _frozen_get_del_attr): an instance of the class
    itself and every field refuse; another name on a subclass goes on to the
    next class. ``captures`` holds the class and its field names, each
    between spaces."""
    name = _special_method_name(which)
    expected: int = 2 if which == _SPECIAL_DELATTR else 3
    if ptr_is_null(args) != 0 or py_tuple_len(args) != expected:
        parts = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(parts, 0, name)
        store_ptr(parts, C_POINTER_SIZE, cstr("() got a wrong number of arguments"))
        return _super_raise_message(3, parts, 2)
    result = null()
    receiver = py_tuple_get(args, 0)
    name_obj = py_tuple_get(args, 1)
    text = _object_name_text(null(), name_obj)
    if ptr_is_null(text) == 0:
        cls = py_tuple_get(captures, 0)
        fields = py_tuple_get(captures, 1)
        actual = _object_receiver_class(receiver)
        if ptr_eq(actual, cls) != 0 or _names_contain(py_str_utf8(fields), text) != 0:
            _raise_frozen_instance(
                cstr("cannot delete field") if which == _SPECIAL_DELATTR else cstr("cannot assign to field"),
                text,
            )
        elif ptr_is_null(actual) != 0:
            _object_typed_error(cstr("super(type, obj): obj ("), receiver,
                                cstr(" instance) is not an instance or subtype of type"))
        else:
            method = py_super_getattr(actual, cls, receiver, name)
            if ptr_is_null(method) == 0:
                rest = py_tuple_new(expected - 1)
                if ptr_is_null(rest) == 0:
                    py_tuple_set_item(rest, 0, name_obj)
                    if which == _SPECIAL_SETATTR:
                        value = py_tuple_get(args, 2)
                        py_tuple_set_item(rest, 1, value)
                        py_decref(value)
                    result = py_obj_call(method, rest, null())
                    py_decref(rest)
                py_decref(method)
        py_decref(fields)
        py_decref(cls)
    py_decref(name_obj)
    py_decref(receiver)
    return result


def _frozen_setattr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _frozen_store(captures, args, _SPECIAL_SETATTR)


def _frozen_delattr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _frozen_store(captures, args, _SPECIAL_DELATTR)


@c_abi_export("pcc_class_own_member")
def _class_own_member(cls, name) -> int:
    """1 when the body of ``cls`` itself defined ``name``."""
    if _class_method_alias_index(cls, name) >= 0:
        return 1
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 0
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return 0
    found: int = py_dict_contains(attrs, key)
    py_decref(key)
    return found


def _class_install_native(cls, name, function) -> int:
    """Publish NEW ``function`` (consumed) as ``cls``'s own ``name``, while no
    subclass exists. The method table borrows it from the namespace."""
    if ptr_is_null(function) != 0:
        return -1
    status: int = -1
    attrs = py_class_attrs_dict(cls, 1)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(attrs) == 0 and ptr_is_null(key) == 0:
        py_dict_set(attrs, key, function)
        if py_err_occurred() == 0:
            py_class_add_method(cls, name, function)
            status = 0
    if ptr_is_null(key) == 0:
        py_decref(key)
    py_decref(function)
    return status


@c_abi_export("py_class_freeze_fields")
def py_class_freeze_fields(cls, names) -> int:
    """Make ``cls`` a frozen dataclass: install its ``__setattr__`` and
    ``__delattr__``. ``names`` lists the fields, each between spaces.
    Negative with an exception; a class whose body defines either name is a
    TypeError, as in CPython."""
    if not _ptr_is_class(cls):
        py_raise_owned(py_exc_new(3, cstr("a frozen dataclass must be a class that pcc made")))
        return -1
    taken = null()
    if _class_own_member(cls, cstr("__setattr__")) != 0:
        taken = cstr("__setattr__")
    elif _class_own_member(cls, cstr("__delattr__")) != 0:
        taken = cstr("__delattr__")
    if ptr_is_null(taken) == 0:
        parts = stack_alloc(4 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("Cannot overwrite attribute "))
        store_ptr(parts, C_POINTER_SIZE, taken)
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr(" in class "))
        store_ptr(parts, 3 * C_POINTER_SIZE, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
        _super_raise_message(3, parts, 4)
        return -1
    captures = py_tuple_new(2)
    fields = py_str_new(names, strlen(names))
    status: int = -1
    if ptr_is_null(captures) == 0 and ptr_is_null(fields) == 0:
        py_tuple_set_item(captures, 0, cls)
        py_tuple_set_item(captures, 1, fields)
        status = _class_install_native(cls, cstr("__setattr__"), py_func_new_bound(
            _frozen_setattr_entry, captures, cstr("__setattr__"), null()))
        if status == 0:
            status = _class_install_native(cls, cstr("__delattr__"), py_func_new_bound(
                _frozen_delattr_entry, captures, cstr("__delattr__"), null()))
    if ptr_is_null(fields) == 0:
        py_decref(fields)
    if ptr_is_null(captures) == 0:
        py_decref(captures)
    return status


# Namespace application reuses the special-call frame and exception protocol.
# The source storage and its eager item snapshot are independent owners.
_CLASS_APPLY_CLASS = 1
_CLASS_APPLY_NAMESPACE = 2
_CLASS_APPLY_STORAGE = 3
_CLASS_APPLY_ITEMS = 4
_CLASS_APPLY_PAIR = 5
_CLASS_APPLY_KEY = 6
_CLASS_APPLY_VALUE = 7
_CLASS_APPLY_SLOT_COUNT = 14
define_global_i32("pcc_class_apply_borrowed_map", -2)


@c_abi_export("pcc_class_apply_adopt")
def _class_apply_adopt(slots: c_ptr, tokens: c_ptr, index: int) -> int:
    if _special_adopt(slots, tokens, index) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, index * C_POINTER_SIZE)) != 0 or py_err_occurred() != 0:
        return _special_error(cstr("class namespace snapshot item acquisition failed"))
    return 0


def _class_apply_namespace_body(slots: c_ptr, tokens: c_ptr) -> int:
    if not _ptr_is_class(load_ptr(slots, _CLASS_APPLY_CLASS * C_POINTER_SIZE)):
        return _special_error(cstr("namespace destination must be a class"))
    if py_dict_storage_slots(ptr_add(slots, _CLASS_APPLY_NAMESPACE * C_POINTER_SIZE),
            ptr_add(slots, _CLASS_APPLY_STORAGE * C_POINTER_SIZE)) != 0:
        return -1
    if _class_apply_adopt(slots, tokens, _CLASS_APPLY_STORAGE) != 0:
        return -1
    store_ptr(slots, _CLASS_APPLY_ITEMS * C_POINTER_SIZE,
              py_dict_items(load_ptr(slots, _CLASS_APPLY_STORAGE * C_POINTER_SIZE)))
    if _class_apply_adopt(slots, tokens, _CLASS_APPLY_ITEMS) != 0:
        return -1
    count: int = py_list_len(load_ptr(slots, _CLASS_APPLY_ITEMS * C_POINTER_SIZE))
    index: int = 0
    while index < count:
        store_ptr(slots, _CLASS_APPLY_PAIR * C_POINTER_SIZE,
                  py_list_get(load_ptr(slots, _CLASS_APPLY_ITEMS * C_POINTER_SIZE), index))
        if _class_apply_adopt(slots, tokens, _CLASS_APPLY_PAIR) != 0:
            return -1
        store_ptr(slots, _CLASS_APPLY_KEY * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _CLASS_APPLY_PAIR * C_POINTER_SIZE), 0))
        if _class_apply_adopt(slots, tokens, _CLASS_APPLY_KEY) != 0:
            return -1
        store_ptr(slots, _CLASS_APPLY_VALUE * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _CLASS_APPLY_PAIR * C_POINTER_SIZE), 1))
        if _class_apply_adopt(slots, tokens, _CLASS_APPLY_VALUE) != 0:
            return -1
        # Retain the actual key, including non-string dictionary keys. Its
        # separate lease protects equality/hash callbacks and name bytes.
        if py_class_write_namespace_key_slots(ptr_add(slots, _CLASS_APPLY_CLASS * C_POINTER_SIZE),
                ptr_add(slots, _CLASS_APPLY_KEY * C_POINTER_SIZE),
                ptr_add(slots, _CLASS_APPLY_VALUE * C_POINTER_SIZE)) != 0:
            return -1
        _special_drop(slots, tokens, _CLASS_APPLY_VALUE)
        _special_drop(slots, tokens, _CLASS_APPLY_KEY)
        _special_drop(slots, tokens, _CLASS_APPLY_PAIR)
        index = index + 1
    return 0


@c_abi_export("pcc_class_apply_namespace_bound")
def _class_apply_namespace_bound(class_slot: c_ptr, namespace_slot: c_ptr, borrowed: int) -> int:
    slots = stack_alloc(_CLASS_APPLY_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_CLASS_APPLY_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_CLASS_APPLY_SLOT_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == _CLASS_APPLY_SLOT_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _CLASS_APPLY_CLASS, class_slot, borrowed)
        if status == 0:
            status = _special_copy(slots, tokens, _CLASS_APPLY_NAMESPACE, namespace_slot, borrowed)
        if status == 0:
            status = _class_apply_namespace_body(slots, tokens)
    if status != 0:
        _special_error(cstr("class namespace application failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


@c_abi_export("py_class_apply_namespace_dict")
def py_class_apply_namespace_dict(cls, ns) -> int:
    # Compatibility raw ABI: callers keep their borrowed arguments stable
    # through entry. The frame becomes authoritative before scratch opens.
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, cls)
    store_ptr(borrowed, C_POINTER_SIZE, ns)
    pcc_gc_frame_enter(global_addr("pcc_class_apply_borrowed_map"), borrowed)
    status: int = _class_apply_namespace_bound(borrowed, ptr_add(borrowed, C_POINTER_SIZE), 1)
    pcc_gc_frame_leave(borrowed)
    return status


@c_abi_export("py_isinstance")
def py_isinstance(obj, cls) -> int:
    obj = obj
    cls = cls
    # One provenance probe, for `obj`.  `cls` is only compared by address with
    # the validated class of `obj` and its MRO entries, all real classes, so
    # an argument that is not a class never matches -- the answer the former
    # `_ptr_is_class(cls)` probe gave up front.  `_ptr_is_instance` probed
    # `obj` a second time.
    if not _ptr_can_have_header(obj):
        return 0
    tag: int = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_EXC:
        # Exception instances match through their exception-class MRO.
        if py_exc_matches(obj, cls) != 0:
            return 1
        return 0
    if tag == PY_TYPE_CLASS:
        # A class is an instance of its metaclass.
        obj_cls = _metaclass(obj)
    elif tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    elif tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(tag) != 0:
        # The type of an extension object is no class: its MRO names the
        # classes above it (float for numpy.float64).
        return 1 if pcc_capi_type_native_base_issubclass(pcc_capi_cext_type_for_object(obj), cls) > 0 else 0
    else:
        obj_cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(obj_cls) != 0:
        return 0
    if not _ptr_is_class_of_validated_instance(obj_cls):
        return 0
    if ptr_eq(obj_cls, cls) != 0:
        return 1
    n_mro: int = load_i32(obj_cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(obj_cls, PYCLASSOBJECT_MRO_OFFSET)
    i: int = 0
    while i < n_mro:
        m = pcc_gc_load_ptr(obj_cls, ptr_add(mro, i * C_POINTER_SIZE))
        if ptr_eq(m, cls) != 0:
            return 1
        i = i + 1
    return 0


@c_abi_export("pcc_class_super_append")
def _super_append(buf, at: int, text) -> int:
    """Copy the NUL-terminated ``text`` into ``buf`` at ``at``; return the end."""
    pos: int = at
    index: int = 0
    ch: int = load_i8(text, 0) & 0xFF
    while ch != 0:
        store_i8(buf, pos, ch)
        pos = pos + 1
        index = index + 1
        ch = load_i8(text, index) & 0xFF
    return pos


@c_abi_export("pcc_class_super_raise_message")
def _super_raise_message(tag: int, parts, count: int):
    """Raise exception ``tag`` with the ``count`` cstr ``parts`` joined."""
    total: int = 1
    index: int = 0
    while index < count:
        total = total + strlen(load_ptr(parts, index * C_POINTER_SIZE))
        index = index + 1
    buf = malloc(total)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(tag, load_ptr(parts, 0)))
        return null()
    pos: int = 0
    index = 0
    while index < count:
        pos = _super_append(buf, pos, load_ptr(parts, index * C_POINTER_SIZE))
        index = index + 1
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(tag, buf))
    free(buf)
    return null()


@c_abi_export("pcc_class_super_class_name")
def _super_class_name(cls):
    name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    if ptr_is_null(name) != 0:
        return cstr("?")
    return name


def _super_raise_not_type(from_cls):
    """CPython: ``super() argument 1 must be a type, not X``."""
    parts = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("super() argument 1 must be a type, not "))
    shown = py_obj_type_name(from_cls)
    store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
    _super_raise_message(3, parts, 2)
    py_decref(shown)
    return null()


def _super_raise_not_subtype(receiver, receiver_cls, from_cls):
    """CPython: ``super(type, obj): obj (instance of X) is not an instance or
    subtype of type (Y).``, with ``type X`` when ``obj`` is a class."""
    parts = stack_alloc(6 * C_POINTER_SIZE)
    shown = null()
    store_ptr(parts, 0, cstr("super(type, obj): obj ("))
    if ptr_is_null(receiver) == 0 and is_tagged_int(receiver) == 0 and _ptr_is_class(receiver):
        store_ptr(parts, C_POINTER_SIZE, cstr("type "))
        store_ptr(parts, 2 * C_POINTER_SIZE, _super_class_name(receiver))
    elif ptr_is_null(receiver_cls) == 0 and _ptr_is_class(receiver_cls):
        store_ptr(parts, C_POINTER_SIZE, cstr("instance of "))
        store_ptr(parts, 2 * C_POINTER_SIZE, _super_class_name(receiver_cls))
    else:
        store_ptr(parts, C_POINTER_SIZE, cstr("instance of "))
        shown = py_obj_type_name(receiver)
        store_ptr(parts, 2 * C_POINTER_SIZE, py_str_utf8(shown))
    store_ptr(parts, 3 * C_POINTER_SIZE, cstr(") is not an instance or subtype of type ("))
    store_ptr(parts, 4 * C_POINTER_SIZE, _super_class_name(from_cls))
    store_ptr(parts, 5 * C_POINTER_SIZE, cstr(")."))
    _super_raise_message(3, parts, 6)
    if ptr_is_null(shown) == 0:
        py_decref(shown)
    return null()


_PROPERTY_ERROR_CLASS = 0
_PROPERTY_ERROR_ITEMS = 1
_PROPERTY_ERROR_ENTRY = 2
_PROPERTY_ERROR_VALUE = 3
_PROPERTY_ERROR_COUNT = 4
define_global_i32("pcc_property_error_borrowed_map", -2)
define_global_i32("pcc_property_error_owned_map", _PROPERTY_ERROR_COUNT)


def _property_error_set(slots, index: int, value) -> None:
    # The slot owns ``value``, a NEW reference or NULL.
    pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())
    store_ptr(slots, index * C_POINTER_SIZE, value)


def _property_error_find_name(slots, borrowed) -> int:
    """Leave the name that binds the property of ``borrowed`` in slot ENTRY."""
    index: int = 0
    while index < 512:
        attrs = null()
        cls = load_ptr(slots, _PROPERTY_ERROR_CLASS * C_POINTER_SIZE)
        if ptr_is_null(cls) == 0 and _ptr_is_class(cls):
            if index >= load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET):
                return 0
            base = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), index * C_POINTER_SIZE))
            attrs = pcc_gc_load_ptr(base, ptr_add(base, PYCLASSOBJECT_ATTRS_OFFSET))
        else:
            # A class laid out by C code.
            entry = pcc_capi_type_mro_at(cls, index)
            if ptr_is_null(entry) != 0:
                return 0
            owner = pcc_capi_class_type_owner(entry)
            if ptr_is_null(owner) == 0:
                attrs = pcc_gc_load_ptr(owner, ptr_add(owner, PYCLASSOBJECT_ATTRS_OFFSET))
            else:
                attrs = load_ptr(entry, 272)  # tp_dict
        index = index + 1
        if ptr_is_null(attrs) != 0:
            continue
        _property_error_set(slots, _PROPERTY_ERROR_ITEMS, py_dict_items(attrs))
        if ptr_is_null(load_ptr(slots, _PROPERTY_ERROR_ITEMS * C_POINTER_SIZE)) != 0:
            return 0
        item: int = 0
        while item < py_list_len(load_ptr(slots, _PROPERTY_ERROR_ITEMS * C_POINTER_SIZE)):
            _property_error_set(slots, _PROPERTY_ERROR_ENTRY,
                                py_list_get(load_ptr(slots, _PROPERTY_ERROR_ITEMS * C_POINTER_SIZE), item))
            _property_error_set(slots, _PROPERTY_ERROR_VALUE,
                                py_tuple_get(load_ptr(slots, _PROPERTY_ERROR_ENTRY * C_POINTER_SIZE), 1))
            if ptr_eq(load_ptr(slots, _PROPERTY_ERROR_VALUE * C_POINTER_SIZE), load_ptr(borrowed, 0)) != 0:
                _property_error_set(slots, _PROPERTY_ERROR_VALUE,
                                    py_tuple_get(load_ptr(slots, _PROPERTY_ERROR_ENTRY * C_POINTER_SIZE), 0))
                return py_str_check(load_ptr(slots, _PROPERTY_ERROR_VALUE * C_POINTER_SIZE))
            item = item + 1
    return 0


@c_abi_export("pcc_class_property_raise_missing")
def _property_raise_missing(descriptor, obj, tail) -> None:
    """CPython: ``property 'x' of 'C' object has no getter``. A property that
    no class of the object binds has its getter's name, if it has one."""
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, descriptor)
    store_ptr(borrowed, C_POINTER_SIZE, obj)
    pcc_gc_frame_enter(global_addr("pcc_property_error_borrowed_map"), borrowed)
    slots = stack_alloc(_PROPERTY_ERROR_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PROPERTY_ERROR_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_property_error_owned_map"), slots)
    store_ptr(slots, _PROPERTY_ERROR_CLASS * C_POINTER_SIZE, py_type_builtin(obj))
    named: int = _property_error_find_name(slots, borrowed)
    if named == 0:
        _property_error_set(slots, _PROPERTY_ERROR_VALUE, _property_own_name(load_ptr(borrowed, 0)))
        if ptr_is_null(load_ptr(slots, _PROPERTY_ERROR_VALUE * C_POINTER_SIZE)) == 0:
            named = 1
    parts = stack_alloc(7 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("property "))
    store_ptr(parts, C_POINTER_SIZE, cstr("'") if named != 0 else cstr(""))
    store_ptr(parts, 2 * C_POINTER_SIZE,
              py_str_utf8(load_ptr(slots, _PROPERTY_ERROR_VALUE * C_POINTER_SIZE)) if named != 0 else cstr(""))
    store_ptr(parts, 3 * C_POINTER_SIZE, cstr("' of '") if named != 0 else cstr("of '"))
    _property_error_set(slots, _PROPERTY_ERROR_ITEMS, null())
    cls = load_ptr(slots, _PROPERTY_ERROR_CLASS * C_POINTER_SIZE)
    if ptr_is_null(cls) == 0:
        _property_error_set(slots, _PROPERTY_ERROR_ITEMS, py_obj_getattr(cls, cstr("__qualname__")))
    qualname = load_ptr(slots, _PROPERTY_ERROR_ITEMS * C_POINTER_SIZE)
    if ptr_is_null(qualname) == 0 and py_str_check(qualname) != 0:
        store_ptr(parts, 4 * C_POINTER_SIZE, py_str_utf8(qualname))
    else:
        py_clear_exception()
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr("?"))
    store_ptr(parts, 5 * C_POINTER_SIZE, cstr("'"))
    store_ptr(parts, 6 * C_POINTER_SIZE, tail)
    _super_raise_message(6, parts, 7)
    index: int = 0
    while index < _PROPERTY_ERROR_COUNT:
        _property_error_set(slots, index, null())
        index = index + 1
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)


def _super_raise_missing(name):
    """CPython: ``'super' object has no attribute 'name'``."""
    parts = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("'super' object has no attribute '"))
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("'"))
    return _super_raise_message(6, parts, 3)


# ---- object's namespace ----------------------------------------------------
# CPython's lookups reach ``object.__dict__`` at the end of every MRO. The
# root class keeps only the cached ``__new__`` in its attrs dict: internal
# dunder detection walks attrs dicts and method tables and must not find
# object's members. This namespace is read only where CPython's public lookup
# reaches object: the super() walk at the root, the instance getattr miss
# before ``__getattr__``, and the class getattr miss.
@c_abi_export("pcc_class_object_namespace_mutex")
def _object_namespace_mutex() -> c_ptr:
    slot = global_addr("pcc_object_namespace_mutex_bits")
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


@c_abi_export("pcc_class_object_decimal_append")
def _object_decimal_append(buf, pos: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    while count == 0 or value > 0:
        quotient: int = unsigned_div_i64(value, 10)
        store_i8(digits, 23 - count, 48 + value - quotient * 10)
        value = quotient
        count = count + 1
    while count > 0:
        store_i8(buf, pos, load_i8(digits, 24 - count))
        pos = pos + 1
        count = count - 1
    return pos


def _object_type_name(receiver):
    """``type(receiver).__name__`` for an instance, exception object or
    class receiver."""
    if _ptr_is_class(receiver):
        return cstr("type")
    if _member_tag(receiver) == PY_TYPE_EXC:
        exc_class = pcc_gc_load_ptr(receiver, ptr_add(receiver, 16))
        if ptr_is_null(exc_class) == 0 and ptr_is_null(load_ptr(exc_class, PYCLASSOBJECT_NAME_OFFSET)) == 0:
            return load_ptr(exc_class, PYCLASSOBJECT_NAME_OFFSET)
    if _ptr_is_instance(receiver):
        cls = pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls) == 0:
            name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
            if ptr_is_null(name) == 0:
                return name
    return cstr("object")


@c_abi_export("pcc_class_object_call_args")
def _object_call_args(args, slots) -> None:
    """slots[0..2] = self, the extra positional tuple, the keyword dict (owned)."""
    store_ptr(slots, 0, py_tuple_get(args, 0))
    store_ptr(slots, C_POINTER_SIZE, py_tuple_get(args, 1))
    store_ptr(slots, 2 * C_POINTER_SIZE, py_tuple_get(args, 2))


@c_abi_export("pcc_class_object_call_release")
def _object_call_release(slots) -> None:
    index: int = 0
    while index < 3:
        value = load_ptr(slots, index * C_POINTER_SIZE)
        if ptr_is_null(value) == 0:
            py_decref(value)
        index = index + 1


def _object_call_check(slots, name, kind: int, expected: int) -> int:
    return _member_call_check(slots, cstr("object"), name, kind, expected)


@c_abi_export("pcc_class_object_call_arg")
def _object_call_arg(slots, index: int):
    """The ``index``-th extra positional argument, a NEW reference."""
    return py_tuple_get(load_ptr(slots, C_POINTER_SIZE), index)


@c_abi_export("py_builtin_member_captures")
def py_builtin_member_captures() -> c_ptr:
    """The captures of a builtin class's member: self, *args, **kwargs."""
    return _object_member_captures(cstr("self"))


@c_abi_export("py_builtin_member_begin")
def py_builtin_member_begin(args: c_ptr, slots: c_ptr, owner: c_ptr, name: c_ptr,
                            kind: int, expected: int) -> int:
    """Unpack a member call into ``slots`` (three pointers: self, the other
    positional arguments, the keywords) for py_builtin_member_end. 0 when it
    has ``expected`` arguments (-1: any number, -2: keywords too); else -1
    with a TypeError."""
    _object_call_args(args, slots)
    if expected == -2:
        return 0
    if expected < 0:
        expected = _member_call_given(slots)
    return _member_call_check(slots, owner, name, kind, expected)


@c_abi_export("py_builtin_member_end")
def py_builtin_member_end(slots: c_ptr) -> None:
    _object_call_release(slots)


@c_abi_export("py_builtin_member_receiver_error")
def py_builtin_member_receiver_error(kind: int, owner: c_ptr, name: c_ptr, receiver: c_ptr) -> None:
    _member_receiver_error(kind, owner, name, receiver)


@c_abi_export("pcc_class_object_new_ref")
def _object_new_ref(value):
    py_incref(value)
    return value


@c_abi_export("pcc_class_object_receiver_class")
def _object_receiver_class(receiver):
    if _ptr_is_instance(receiver):
        return pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
    return null()


@c_abi_export("pcc_class_object_overrides")
def _object_overrides(cls, name) -> int:
    """Whether a class before the root defines ``name`` (user or builtin)."""
    if ptr_is_null(cls) != 0:
        return 0
    found = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(found) == 0:
        root = global_load_ptr("py_object_root_cache")
        inherited = null()
        if _strs_eq(name, cstr("__new__")) != 0 and ptr_is_null(root) == 0:
            inherited = _object_new_cached(root)
        elif _strs_eq(name, cstr("__init__")) != 0:
            # ``C.__init__ = object.__init__`` overrides nothing.
            inherited = _object_namespace_get(name)
        same: int = ptr_eq(found, inherited)
        py_decref(found)
        if ptr_is_null(inherited) == 0:
            py_decref(inherited)
        return 1 if same == 0 else 0
    return 1 if ptr_is_null(_class_lookup_in_mro(cls, name)) == 0 else 0


def _object_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # CPython object_init: excess arguments are an error unless the type
    # overrides __new__ without overriding __init__.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    extra = load_ptr(slots, C_POINTER_SIZE)
    excess: int = 0
    if ptr_is_null(extra) == 0 and py_tuple_len(extra) != 0:
        excess = 1
    kwargs = load_ptr(slots, 2 * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if py_dict_len(kwargs) != 0:
            excess = 1
    result = null()
    if excess == 0:
        result = _object_new_ref(global_load_ptr("py_None"))
    else:
        cls = _object_receiver_class(load_ptr(slots, 0))
        if _object_overrides(cls, cstr("__init__")) != 0:
            py_raise_owned(py_exc_new(3, cstr(
                "object.__init__() takes exactly one argument (the instance to initialize)")))
        elif _object_overrides(cls, cstr("__new__")) == 0:
            parts = stack_alloc(2 * C_POINTER_SIZE)
            store_ptr(parts, 0, _object_type_name(load_ptr(slots, 0)))
            store_ptr(parts, C_POINTER_SIZE, cstr(
                ".__init__() takes exactly one argument (the instance to initialize)"))
            _super_raise_message(3, parts, 2)
        else:
            result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


def _object_rich_entry(args, name):
    # object_richcompare: __eq__ is identity or NotImplemented, the orderings
    # always NotImplemented.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, name, 0, 1) == 0:
        result = _object_new_ref(global_load_ptr("py_NotImplemented"))
        if _strs_eq(name, cstr("__eq__")) != 0:
            other = _object_call_arg(slots, 0)
            if ptr_eq(other, load_ptr(slots, 0)) != 0:
                py_decref(result)
                result = py_bool_from_bit(1)
            py_decref(other)
    _object_call_release(slots)
    return result


def _object_eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _object_rich_entry(args, cstr("__eq__"))


def _object_lt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _object_rich_entry(args, cstr("__lt__"))


def _object_le_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _object_rich_entry(args, cstr("__le__"))


def _object_gt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _object_rich_entry(args, cstr("__gt__"))


def _object_ge_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _object_rich_entry(args, cstr("__ge__"))


def _object_ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # object_richcompare(Py_NE): ask type(self).__eq__ and invert its answer
    # unless it is NotImplemented.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__ne__"), 0, 1) == 0:
        receiver = load_ptr(slots, 0)
        other = _object_call_arg(slots, 0)
        equal = null()
        cls = _object_receiver_class(receiver)
        if ptr_is_null(cls) == 0:
            method = py_class_getattr(cls, cstr("__eq__"))
            if ptr_is_null(method) == 0:
                pair = py_tuple_new(2)
                if ptr_is_null(pair) == 0:
                    py_tuple_set_item(pair, 0, receiver)
                    py_tuple_set_item(pair, 1, other)
                    equal = py_obj_call(method, pair, null())
                    py_decref(pair)
                py_decref(method)
        elif ptr_eq(receiver, other) != 0:
            equal = py_bool_from_bit(1)
        else:
            equal = _object_new_ref(global_load_ptr("py_NotImplemented"))
        if ptr_is_null(equal) == 0:
            if ptr_eq(equal, global_load_ptr("py_NotImplemented")) != 0:
                result = equal
            else:
                truth: int = py_obj_truthy(equal)
                py_decref(equal)
                if py_err_occurred() == 0:
                    result = py_bool_from_bit(1 if truth == 0 else 0)
        py_decref(other)
    _object_call_release(slots)
    return result


def _type_call_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # type.__call__(cls, *args, **kwargs): build an instance of cls through
    # its __new__ and __init__, without consulting its metaclass's __call__
    # again (a metaclass __call__ reaches it through super()).
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _type_receiver_check(slots, 0, cstr("__call__")) != 0:
        result = py_obj_call_default(
            load_ptr(slots, 0), load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE),
        )
    _object_call_release(slots)
    return result


def _type_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # type.__init__(cls, name, bases, namespace): type.__new__ has made the
    # class, so only the arguments are checked.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _type_receiver_check(slots, 0, cstr("__init__")) != 0:
        given: int = _member_call_given(slots)
        if given == 1 and _member_call_keywords(slots) != 0:
            py_raise_owned(py_exc_new(3, cstr("type.__init__() takes no keyword arguments")))
        elif given != 1 and given != 3:
            py_raise_owned(py_exc_new(3, cstr("type.__init__() takes 1 or 3 arguments")))
        else:
            result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


def _type_receiver_check(slots, kind: int, name) -> int:
    """1 when a member of type got a class; else 0 with CPython's TypeError."""
    receiver = load_ptr(slots, 0)
    if ptr_is_null(receiver) == 0 and is_tagged_int(receiver) == 0:
        if _ptr_is_class(receiver) or pcc_capi_is_type_object_value(receiver) != 0:
            return 1
    _member_receiver_error(kind, cstr("type"), name, receiver)
    return 0


def _type_check_entry(args, name, subclass: int):
    # type.__instancecheck__(cls, instance) and type.__subclasscheck__(cls,
    # subclass): the checks a metaclass hook falls back on, which ask no hook
    # again (CPython's _PyObject_RealIsInstance and _PyObject_RealIsSubclass).
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    receiver = load_ptr(slots, 0)
    if _type_receiver_check(slots, 1, name) != 0 and _member_call_check(slots, cstr("type"), name, 1, 1) == 0:
        operand = _object_call_arg(slots, 0)
        matched: int = 0
        if subclass != 0:
            matched = py_obj_issubclass_real(operand, receiver)
        else:
            matched = py_obj_isinstance_real(operand, receiver)
        py_decref(operand)
        if matched >= 0:
            result = py_bool_from_bit(matched)
    _object_call_release(slots)
    return result


def _type_instancecheck_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _type_check_entry(args, cstr("__instancecheck__"), 0)


def _type_subclasscheck_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _type_check_entry(args, cstr("__subclasscheck__"), 1)


def _type_store(cls, name, value, delete: int) -> int:
    """type's own rule for ``cls.name = value`` and ``del cls.name``, which
    asks no metaclass hook: 0, or -1 with an exception."""
    status: int = py_class_setattr(cls, name, value) if delete == 0 else py_class_delattr(cls, name)
    if status == 0:
        return 0
    if py_err_occurred() == 0:
        parts = stack_alloc(5 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("type object '"))
        store_ptr(parts, C_POINTER_SIZE, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' has no attribute '"))
        store_ptr(parts, 3 * C_POINTER_SIZE, name)
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr("'"))
        _super_raise_message(6, parts, 5)
        pcc_attribute_error_context(cls, name)
    return -1


@c_abi_export("py_type_generic_setattr")
def py_type_generic_setattr(cls, name, value) -> int:
    """``type.__setattr__(cls, name, value)``; negative with an exception."""
    if not _ptr_is_class(cls):
        _member_receiver_error(0, cstr("type"), cstr("__setattr__"), cls)
        return -1
    return _type_store(cls, name, value, 0)


@c_abi_export("py_type_generic_delattr")
def py_type_generic_delattr(cls, name) -> int:
    """``type.__delattr__(cls, name)``; negative with an exception."""
    if not _ptr_is_class(cls):
        _member_receiver_error(0, cstr("type"), cstr("__delattr__"), cls)
        return -1
    return _type_store(cls, name, null(), 1)


def _type_store_entry(args, name, delete: int):
    """``type.__setattr__(cls, name, value)`` and ``type.__delattr__(cls,
    name)``: type's own rule, which asks no metaclass hook."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    receiver = load_ptr(slots, 0)
    if not _ptr_is_class(receiver):
        _member_receiver_error(0, cstr("type"), name, receiver)
    elif _member_call_check(slots, cstr("type"), name, 0, 2 - delete) == 0:
        name_obj = _object_call_arg(slots, 0)
        text = _object_name_text(slots, name_obj)
        if ptr_is_null(text) == 0:
            value = null() if delete != 0 else _object_call_arg(slots, 1)
            if _type_store(receiver, text, value, delete) == 0:
                result = _object_new_ref(global_load_ptr("py_None"))
            if ptr_is_null(value) == 0:
                py_decref(value)
        if ptr_is_null(name_obj) == 0:
            py_decref(name_obj)
    _object_call_release(slots)
    return result


def _type_setattr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _type_store_entry(args, cstr("__setattr__"), 0)


def _type_delattr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _type_store_entry(args, cstr("__delattr__"), 1)


def _type_no_arguments(slots, name) -> int:
    """0 when a method of type got nothing besides the class; the error names
    the class, as for a method bound to it."""
    receiver = load_ptr(slots, 0)
    owner = cstr("type")
    if _ptr_is_class(receiver):
        owner = load_ptr(receiver, PYCLASSOBJECT_NAME_OFFSET)
    return _member_call_check(slots, owner, name, 1, 0)


def _type_subclasses_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # type.__subclasses__(cls)
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    name = cstr("__subclasses__")
    if _type_receiver_check(slots, 1, name) != 0 and _type_no_arguments(slots, name) == 0:
        result = _class_subclasses(load_ptr(slots, 0))
    _object_call_release(slots)
    return result


def _type_mro_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # type.mro(cls): the method resolution order as a new list.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _type_receiver_check(slots, 1, cstr("mro")) != 0 and _type_no_arguments(slots, cstr("mro")) == 0:
        order = py_obj_getattr(load_ptr(slots, 0), cstr("__mro__"))
        if ptr_is_null(order) == 0:
            result = py_list_new(0)
            count: int = py_tuple_len(order)
            index: int = 0
            while index < count and ptr_is_null(result) == 0:
                entry = py_tuple_get(order, index)
                py_list_append(result, entry)
                py_decref(entry)
                index = index + 1
            py_decref(order)
    _object_call_release(slots)
    return result


@c_abi_export("pcc_class_type_method_name")
def _type_method_name(name) -> int:
    """Whether ``name`` is a method of type that every class reads bound."""
    return _names_contain(cstr(" __instancecheck__ __subclasscheck__ __subclasses__ mro "), name)


def _type_member_new(name):
    """A NEW function for member ``name`` of builtin type's namespace."""
    is_call: int = _strs_eq(name, cstr("__call__"))
    is_store: int = _strs_eq(name, cstr("__setattr__"))
    is_delete: int = _strs_eq(name, cstr("__delattr__"))
    is_init: int = _strs_eq(name, cstr("__init__"))
    captures = _object_member_captures(cstr("self"))
    if ptr_is_null(captures) != 0:
        return null()
    function = null()
    if is_call != 0:
        function = py_func_new_bound(_type_call_entry, captures, cstr("__call__"), null())
    elif is_init != 0:
        function = py_func_new_bound(_type_init_entry, captures, cstr("__init__"), null())
    elif is_store != 0:
        function = py_func_new_bound(_type_setattr_entry, captures, cstr("__setattr__"), null())
    elif is_delete != 0:
        function = py_func_new_bound(_type_delattr_entry, captures, cstr("__delattr__"), null())
    elif _strs_eq(name, cstr("__instancecheck__")) != 0:
        function = py_func_new_bound(_type_instancecheck_entry, captures, cstr("__instancecheck__"), null())
    elif _strs_eq(name, cstr("__subclasscheck__")) != 0:
        function = py_func_new_bound(_type_subclasscheck_entry, captures, cstr("__subclasscheck__"), null())
    elif _strs_eq(name, cstr("__subclasses__")) != 0:
        function = py_func_new_bound(_type_subclasses_entry, captures, cstr("__subclasses__"), null())
    else:
        function = py_func_new_bound(_type_mro_entry, captures, cstr("mro"), null())
    py_decref(captures)
    return function


@c_abi_export("pcc_class_type_namespace_get")
def _type_namespace_get(name):
    """Member ``name`` of builtin type's namespace, a new reference, or NULL:
    ``__call__``, ``__init__``, ``__setattr__`` and ``__delattr__``, which
    super() reaches from a metaclass, and the methods every class also reads
    as an attribute (_type_method_name)."""
    if (_type_method_name(name) == 0
            and _names_contain(cstr(" __call__ __init__ __setattr__ __delattr__ "), name) == 0):
        return null()
    namespace = _root_namespace(1)
    if ptr_is_null(namespace) != 0:
        return null()
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return null()
    member = py_dict_get(namespace, key)
    py_decref(key)
    return member


def _property_own_name(descriptor):
    """A NEW str: the name of a property's getter, or NULL."""
    descriptor = pcc_descriptor_owned(descriptor, PY_TYPE_PROPERTY)
    if ptr_is_null(descriptor) != 0:
        return null()
    out = stack_alloc(C_POINTER_SIZE)
    status: int = _instance_field_load(descriptor, PYPROPERTYOBJECT_FGET_OFFSET, out)
    py_decref(descriptor)
    if status != 0:
        return null()
    getter = load_ptr(out, 0)
    if ptr_is_null(getter) != 0:
        return null()
    name = py_obj_getattr(getter, cstr("__name__"))
    py_decref(getter)
    if ptr_is_null(name) != 0:
        py_clear_exception()
    elif _object_is_str(name) == 0:
        py_decref(name)
        return null()
    return name


def _function_call_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # function.__call__(self, *args, **kwargs), also of a method and of a
    # builtin function.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    receiver = load_ptr(slots, 0)
    if _member_tag(receiver) != PY_TYPE_FUNC:
        _member_receiver_error(0, cstr("function"), cstr("__call__"), receiver)
    else:
        result = py_obj_call(receiver, load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE))
    _object_call_release(slots)
    return result


@c_abi_export("py_function_call_member")
def py_function_call_member():
    """The ``__call__`` of the function types, NEW, or NULL."""
    captures = _object_member_captures(cstr("self"))
    if ptr_is_null(captures) != 0:
        return null()
    function = py_func_new_bound(_function_call_entry, captures, cstr("__call__"), null())
    py_decref(captures)
    return function


@c_abi_export("py_descriptor_protocol_method")
def py_descriptor_protocol_method(descriptor, name):
    """The member ``name`` of a property, classmethod or staticmethod object,
    bound to it: a new reference, or NULL for any other name."""
    tag: int = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    index: int = _DESCRIPTOR_NAMESPACE
    if tag == PY_TYPE_STATICMETHOD:
        index = 15
    elif tag == PY_TYPE_CLASSMETHOD:
        index = 16
    if pcc_descriptor_is_attribute(name) != 0:
        return null()
    function = _builtin_namespace_get(index, name)
    if ptr_is_null(function) != 0:
        return null()
    bound = py_instance_bind_method(function, descriptor, load_ptr(function, 72))
    py_decref(function)
    return bound


def _object_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__repr__"), 0, 0) == 0:
        result = py_obj_default_repr(load_ptr(slots, 0))
    _object_call_release(slots)
    return result


def _object_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # object_str: repr(self), so a user __repr__ answers.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__str__"), 0, 0) == 0:
        result = py_obj_repr(load_ptr(slots, 0))
    _object_call_release(slots)
    return result


def _object_hash_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__hash__"), 0, 0) == 0:
        receiver = load_ptr(slots, 0)
        tag: int = _member_tag(receiver)
        # None, slices and the method types have their own tp_hash, and no
        # namespace of their own to keep it.
        if tag == PY_TYPE_NONE or tag == PY_TYPE_FUNC or py_obj_is_slice(receiver) != 0:
            result = py_int_from_i64(py_obj_hash(receiver))
        else:
            result = py_int_from_i64(py_obj_identity_hash(receiver))
    _object_call_release(slots)
    return result


def _object_type_error(head, middle, tail):
    parts = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(parts, 0, head)
    store_ptr(parts, C_POINTER_SIZE, middle)
    store_ptr(parts, 2 * C_POINTER_SIZE, tail)
    return _super_raise_message(3, parts, 3)


def _object_is_str(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    if _ptr_can_have_header(value) and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return 1
    return 0


@c_abi_export("pcc_class_object_typed_error")
def _object_typed_error(head, value, tail):
    """TypeError head + type(value).__name__ + tail."""
    shown = py_obj_type_name(value)
    if ptr_is_null(shown) != 0:
        return null()
    _object_type_error(head, py_str_utf8(shown), tail)
    py_decref(shown)
    return null()


def _object_name_text(slots, value):
    """The C text of a str attribute name, or NULL after CPython's TypeError."""
    if _object_is_str(value) != 0:
        return py_str_utf8(value)
    _object_typed_error(cstr("attribute name must be string, not '"), value, cstr("'"))
    return null()


def _object_format_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # object___format__: a str spec; non-empty is a TypeError, else str(self).
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__format__"), 1, 1) == 0:
        spec = _object_call_arg(slots, 0)
        if _object_is_str(spec) == 0:
            py_raise_argument_error(cstr("__format__() argument must be str, not "), spec)
        elif py_str_byte_len(spec) != 0:
            py_raise_type_named_error(cstr("unsupported format string passed to "),
                                      load_ptr(slots, 0), cstr(".__format__"))
        else:
            result = py_obj_str(load_ptr(slots, 0))
        if ptr_is_null(spec) == 0:
            py_decref(spec)
    _object_call_release(slots)
    return result


@c_abi_export("pcc_class_is_c_object")
def _is_c_object(value) -> int:
    """Whether ``value`` is an instance of a C extension type."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return pcc_capi_is_cext_type_tag(load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET))


def _object_store_c_attribute(receiver, name_obj, value):
    """None after object.__setattr__/__delattr__ on a C object, or NULL."""
    if PyObject_GenericSetAttr(receiver, name_obj, value) != 0:
        return null()
    return _object_new_ref(global_load_ptr("py_None"))


def _object_getattribute_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__getattribute__"), 0, 1) == 0:
        name_obj = _object_call_arg(slots, 0)
        text = _object_name_text(slots, name_obj)
        if ptr_is_null(text) == 0:
            result = py_obj_getattr_default(load_ptr(slots, 0), text)
        if ptr_is_null(name_obj) == 0:
            py_decref(name_obj)
    _object_call_release(slots)
    return result


@c_abi_export("pcc_class_object_missing_attribute")
def _object_missing_attribute(receiver, text, tail) -> c_ptr:
    # The receiver can be of any builtin type: object.__setattr__((1,), "a", 2).
    shown = py_obj_type_name(receiver)
    if ptr_is_null(shown) != 0:
        return null()
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("'"))
    store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' object has no attribute '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, text)
    store_ptr(parts, 4 * C_POINTER_SIZE, tail)
    _super_raise_message(6, parts, 5)
    py_decref(shown)
    pcc_attribute_error_context(receiver, text)
    return null()


@c_abi_export("py_type_refuse_object_store")
def py_type_refuse_object_store(cls, name) -> int:
    """object's ``__setattr__`` or ``__delattr__`` applied to a class, which
    would pass type's own checks by: CPython's TypeError."""
    shown = py_obj_type_name(cls)
    if ptr_is_null(shown) != 0:
        return -1
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("can't apply this "))
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr(" to "))
    store_ptr(parts, 3 * C_POINTER_SIZE, py_str_utf8(shown))
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr(" object"))
    _super_raise_message(3, parts, 5)
    py_decref(shown)
    return -1


def _object_setattr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # PyObject_GenericSetAttr: no user __setattr__ is consulted.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__setattr__"), 0, 2) == 0:
        name_obj = _object_call_arg(slots, 0)
        value = _object_call_arg(slots, 1)
        text = _object_name_text(slots, name_obj)
        if ptr_is_null(text) == 0:
            receiver = load_ptr(slots, 0)
            if _is_c_object(receiver) != 0:
                result = _object_store_c_attribute(receiver, name_obj, value)
            elif _ptr_is_class(receiver):
                py_type_refuse_object_store(receiver, cstr("__setattr__"))
            elif _ptr_is_instance(receiver):
                if py_obj_generic_setattr(receiver, text, value) == 0:
                    result = _object_new_ref(global_load_ptr("py_None"))
            elif py_err_occurred() == 0:
                _object_missing_attribute(receiver, text,
                                          cstr("' and no __dict__ for setting new attributes"))
        if ptr_is_null(value) == 0:
            py_decref(value)
        if ptr_is_null(name_obj) == 0:
            py_decref(name_obj)
    _object_call_release(slots)
    return result


def _object_delattr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__delattr__"), 0, 1) == 0:
        name_obj = _object_call_arg(slots, 0)
        text = _object_name_text(slots, name_obj)
        if ptr_is_null(text) == 0:
            receiver = load_ptr(slots, 0)
            if _is_c_object(receiver) != 0:
                result = _object_store_c_attribute(receiver, name_obj, null())
            elif _ptr_is_class(receiver):
                py_type_refuse_object_store(receiver, cstr("__delattr__"))
            elif _ptr_is_instance(receiver):
                if py_obj_generic_delattr(receiver, text) == 0:
                    result = _object_new_ref(global_load_ptr("py_None"))
            elif py_err_occurred() == 0:
                _object_missing_attribute(receiver, text, cstr("'"))
        if ptr_is_null(name_obj) == 0:
            py_decref(name_obj)
    _object_call_release(slots)
    return result


# The capacity of a dict without tables of its own (pcc_dict_no_tables of
# py_dict.py).
_DICT_NO_TABLES = 1


@c_abi_export("py_obj_sizeof")
def py_obj_sizeof(o) -> int:
    """The bytes of ``o`` and of the storage it owns in pcc's layout, as each
    implementation reports its own; the objects it refers to are not counted."""
    if is_tagged_int(o) != 0:
        return PYINTOBJECT_DIGITS_OFFSET + 8
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_INT:
        return PYINTOBJECT_DIGITS_OFFSET + load_i32(o, PYINTOBJECT_NDIGITS_OFFSET) * 4
    if tag == PY_TYPE_STR:
        return PYSTROBJECT_DATA_OFFSET + load_i64(o, PYSTROBJECT_BYTE_LEN_OFFSET) + 1
    if tag == PY_TYPE_BYTES:
        return PYBYTESOBJECT_DATA_OFFSET + load_i64(o, PYBYTESOBJECT_BYTE_LEN_OFFSET) + 1
    if tag == PY_TYPE_BYTEARRAY:
        return PYBYTEARRAYOBJECT_DATA_OFFSET + 8 + load_i64(o, PYBYTEARRAYOBJECT_CAPACITY_OFFSET)
    if tag == PY_TYPE_LIST:
        return PYLISTOBJECT_SIZE + load_i64(o, PYLISTOBJECT_CAPACITY_OFFSET) * C_POINTER_SIZE
    if tag == PY_TYPE_TUPLE:
        return PYTUPLEOBJECT_SIZE + load_i64(o, PYTUPLEOBJECT_LEN_OFFSET) * C_POINTER_SIZE
    if tag == PY_TYPE_DICT and load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:
        return PYDICTOBJECT_SIZE
    if tag == PY_TYPE_DICT or tag == PY_TYPE_SET:
        # An index word and an entry for each place of the table.
        return PYDICTOBJECT_SIZE + load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) * (DICTENTRY_SIZE + 8)
    size: int = PYINSTANCEOBJECT_SIZE
    cls = _object_receiver_class(o)
    if ptr_is_null(cls) == 0:
        size = load_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET)
    return size


def _object_sizeof_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__sizeof__"), 1, 0) == 0:
        result = py_int_from_i64(py_obj_sizeof(load_ptr(slots, 0)))
    _object_call_release(slots)
    return result


def _reduction_call(name, slots, count: int) -> c_ptr:
    """NEW result of ``name`` in the _pcc_reduce module with the first
    ``count`` objects of ``slots``. NULL without an exception when the program
    does not hold the module."""
    module = py_linked_module_import(cstr("_pcc_reduce"))
    if ptr_is_null(module) != 0:
        return null()
    function = py_obj_getattr(module, name)
    py_decref(module)
    if ptr_is_null(function) != 0:
        return null()
    result = null()
    args = py_tuple_new(count)
    if ptr_is_null(args) == 0:
        index: int = 0
        while index < count:
            py_tuple_set_item(args, index, load_ptr(slots, index * C_POINTER_SIZE))
            index = index + 1
        result = py_obj_call(function, args, null())
        py_decref(args)
    py_decref(function)
    return result


def _slot_state(receiver, cls):
    """A NEW dict of the bound ``__slots__`` of an instance, those of the most
    derived class first, as copyreg._slotnames lists them; NULL when none is
    bound, or with an exception on failure."""
    state = null()
    value_out = stack_alloc(C_POINTER_SIZE)
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        n_slots: int = 0
        if (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) != 0:
            n_slots = load_i32(owner, PYCLASSOBJECT_N_FIELDS_OFFSET)
        names = load_ptr(owner, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
        position: int = 0
        while position < n_slots:
            name = load_ptr(names, position * C_POINTER_SIZE)
            field: int = _lookup_field_index(cls, name)
            store_ptr(value_out, 0, null())
            # A layout repeats the slots of the bases: they come on their turn.
            if field >= 0 and _slot_of_later_base(cls, index, name) == 0:
                if _instance_field_load(receiver, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE,
                                        value_out) != 0:
                    if ptr_is_null(state) == 0:
                        py_decref(state)
                    return null()
            value = load_ptr(value_out, 0)
            if ptr_is_null(value) == 0:
                if ptr_is_null(state) != 0:
                    state = py_dict_new()
                key = _field_name_key(owner, position)
                if ptr_is_null(state) == 0 and ptr_is_null(key) == 0:
                    py_dict_set(state, key, value)
                if ptr_is_null(key) == 0:
                    py_decref(key)
                py_decref(value)
                if py_err_occurred() != 0:
                    if ptr_is_null(state) == 0:
                        py_decref(state)
                    return null()
            position = position + 1
        index = index + 1
    return state


def _slot_of_later_base(cls, index: int, name) -> int:
    """Whether a class after position ``index`` of the MRO lays out slot ``name``."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index = index + 1
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ((load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) != 0
                and _lookup_field_index(owner, name) >= 0):
            return 1
        index = index + 1
    return 0


def _c_object_state(slots: c_ptr) -> c_ptr:
    """NEW state of the instance of a C type in ``slots``: its ``__dict__``
    with the ``__slots__`` of its Python classes, or None."""
    result = _reduction_call(cstr("object_getstate"), slots, 1)
    if ptr_is_null(result) == 0 or py_err_occurred() != 0:
        return result
    # A program without pickle: only the dict.
    result = py_obj_getattr_maybe(load_ptr(slots, 0), cstr("__dict__"))
    if ptr_is_null(result) != 0:
        if py_err_occurred() != 0:
            return null()
        return _object_new_ref(global_load_ptr("py_None"))
    if py_dict_len(result) == 0:
        py_decref(result)
        result = _object_new_ref(global_load_ptr("py_None"))
    return result


def _object_getstate_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # object_getstate_default: the instance dict, None for an empty or missing
    # one; with bound __slots__ a pair of that and the dict of the slots.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__getstate__"), 1, 0) == 0:
        receiver = load_ptr(slots, 0)
        cls = _object_receiver_class(receiver)
        if _is_c_object(receiver) != 0:
            result = _c_object_state(slots)
        elif ptr_is_null(cls) == 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
            result = _object_new_ref(global_load_ptr("py_None"))
        else:
            result = py_obj_getattr_maybe(receiver, cstr("__dict__"))
            if ptr_is_null(result) == 0 and py_dict_len(result) == 0:
                py_decref(result)
                result = null()
            if ptr_is_null(result) != 0:
                if py_err_occurred() != 0 and py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0:  # AttributeError
                    py_clear_exception()
                if py_err_occurred() == 0:
                    result = _object_new_ref(global_load_ptr("py_None"))
        if ptr_is_null(result) == 0 and ptr_is_null(cls) == 0 and _ptr_is_instance(receiver):
            slot_values = _slot_state(receiver, cls)
            if ptr_is_null(slot_values) == 0:
                pair = py_tuple_new(2)
                if ptr_is_null(pair) == 0:
                    py_tuple_set_item(pair, 0, result)
                    py_tuple_set_item(pair, 1, slot_values)
                py_decref(slot_values)
                py_decref(result)
                result = pair
            elif py_err_occurred() != 0:
                py_decref(result)
                result = null()
    _object_call_release(slots)
    return result


def _object_gap_entry(args, name, why):
    # A runtime capability gap, reported explicitly as NotImplementedError.
    parts = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(parts, 0, name)
    store_ptr(parts, C_POINTER_SIZE, cstr(" is not implemented natively: "))
    store_ptr(parts, 2 * C_POINTER_SIZE, why)
    return _super_raise_message(11, parts, 3)


def _object_reduction(args, slots, protocol, label) -> c_ptr:
    """NEW reduction of the receiver in ``slots`` for the owned ``protocol``,
    which it releases."""
    if ptr_is_null(protocol) != 0:
        return null()
    operands = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(operands, 0, load_ptr(slots, 0))
    store_ptr(operands, C_POINTER_SIZE, protocol)
    result = _reduction_call(cstr("object_reduce"), operands, 2)
    py_decref(protocol)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        return _object_gap_entry(args, label, cstr("it needs pickle"))
    return result


def _object_reduce_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """object.__reduce__(): the reduction of protocol 0."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__reduce__"), 1, 0) == 0:
        result = _object_reduction(args, slots, py_int_from_i64(0), cstr("object.__reduce__()"))
    _object_call_release(slots)
    return result


def _object_overrides_reduce(receiver) -> int:
    """Whether ``receiver``'s type has a ``__reduce__`` other than object's;
    -1 with an exception on failure."""
    cls = py_type_builtin(receiver)
    if ptr_is_null(cls) != 0:
        return -1
    found = py_obj_getattr_maybe(cls, cstr("__reduce__"))
    py_decref(cls)
    if ptr_is_null(found) != 0:
        return -1 if py_err_occurred() != 0 else 0
    own = _object_namespace_get(cstr("__reduce__"))
    differs: int = 1
    if ptr_eq(found, own) != 0:
        differs = 0
    if ptr_is_null(own) == 0:
        py_decref(own)
    py_decref(found)
    return differs


def _object_reduce_ex_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """object.__reduce_ex__(protocol): the ``__reduce__`` of a type that has
    its own, else the reduction of _pcc_reduce. An object of a C type without
    a reduction cannot be pickled."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__reduce_ex__"), 1, 1) == 0:
        receiver = load_ptr(slots, 0)
        overridden: int = _object_overrides_reduce(receiver)
        if overridden > 0:
            method = py_obj_getattr(receiver, cstr("__reduce__"))
            empty = py_tuple_new(0)
            if ptr_is_null(method) == 0 and ptr_is_null(empty) == 0:
                result = py_obj_call(method, empty, null())
            if ptr_is_null(empty) == 0:
                py_decref(empty)
            if ptr_is_null(method) == 0:
                py_decref(method)
        elif overridden == 0 and _is_c_object(receiver) != 0:
            protocol = _object_call_arg(slots, 0)
            if ptr_is_null(protocol) == 0:
                operands = stack_alloc(2 * C_POINTER_SIZE)
                store_ptr(operands, 0, receiver)
                store_ptr(operands, C_POINTER_SIZE, protocol)
                result = _reduction_call(cstr("native_reduce"), operands, 2)
                py_decref(protocol)
        elif overridden == 0:
            result = _object_reduction(args, slots, _object_call_arg(slots, 0), cstr("object.__reduce_ex__()"))
        if overridden == 0 and ptr_is_null(result) != 0 and py_err_occurred() == 0:
            _object_type_error(cstr("cannot pickle '"), load_ptr(pcc_capi_cext_type_for_object(receiver), 32),
                               cstr("' object"))
    _object_call_release(slots)
    return result


def _object_dir_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    incoming = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, incoming)
    result = null()
    if _object_call_check(incoming, cstr("__dir__"), 1, 0) == 0:
        result = _dir_object_result(incoming)
    _object_call_release(incoming)
    return result


def _object_init_subclass_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # A classmethod taking no arguments.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__init_subclass__"), 2, 0) == 0:
        result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


def _object_subclasshook_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__subclasshook__"), 2, 1) == 0:
        result = _object_new_ref(global_load_ptr("py_NotImplemented"))
    _object_call_release(slots)
    return result


def _object_namespace_add(namespace, name, value, wrap: int) -> int:
    """Store NEW ``value`` (consumed) under ``name``; ``wrap`` 1 makes it a classmethod."""
    if ptr_is_null(value) != 0:
        return -1
    stored = value
    if wrap != 0:
        stored = py_classmethod_new(value)
        py_decref(value)
        if ptr_is_null(stored) != 0:
            return -1
    status: int = -1
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) == 0:
        py_dict_set(namespace, key, stored)
        if py_err_occurred() == 0:
            status = 0
        py_decref(key)
    py_decref(stored)
    return status


def _type_namespace_build():
    """A NEW dict of the members of type that this runtime implements."""
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        return null()
    status: int = 0
    status = status | _object_namespace_add(namespace, cstr("__call__"), _type_member_new(cstr("__call__")), 0)
    status = status | _object_namespace_add(namespace, cstr("__init__"), _type_member_new(cstr("__init__")), 0)
    status = status | _object_namespace_add(namespace, cstr("__setattr__"), _type_member_new(cstr("__setattr__")), 0)
    status = status | _object_namespace_add(namespace, cstr("__delattr__"), _type_member_new(cstr("__delattr__")), 0)
    status = status | _object_namespace_add(namespace, cstr("__instancecheck__"), _type_member_new(cstr("__instancecheck__")), 0)
    status = status | _object_namespace_add(namespace, cstr("__subclasscheck__"), _type_member_new(cstr("__subclasscheck__")), 0)
    status = status | _object_namespace_add(namespace, cstr("__subclasses__"), _type_member_new(cstr("__subclasses__")), 0)
    status = status | _object_namespace_add(namespace, cstr("mro"), _type_member_new(cstr("mro")), 0)
    if status != 0:
        py_decref(namespace)
        return _class_require_result(null(), cstr("type namespace"),
                                     cstr("type namespace construction failed"))
    return namespace


def _object_namespace_build():
    """A NEW dict of object's members (CPython 3.15 ``vars(object)``)."""
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        return null()
    # Each entry appears directly in py_func_new_bound so the port compiler
    # passes its code address (a function value through a helper would be
    # boxed as an object).
    self_captures = _object_member_captures(cstr("self"))
    cls_captures = _object_member_captures(cstr("cls"))
    status: int = 0
    if ptr_is_null(self_captures) != 0 or ptr_is_null(cls_captures) != 0:
        status = -1
    else:
        status = status | _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_object_init_entry, self_captures, cstr("__init__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_object_repr_entry, self_captures, cstr("__repr__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_object_str_entry, self_captures, cstr("__str__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__hash__"), py_func_new_bound(_object_hash_entry, self_captures, cstr("__hash__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__eq__"), py_func_new_bound(_object_eq_entry, self_captures, cstr("__eq__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__ne__"), py_func_new_bound(_object_ne_entry, self_captures, cstr("__ne__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__lt__"), py_func_new_bound(_object_lt_entry, self_captures, cstr("__lt__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__le__"), py_func_new_bound(_object_le_entry, self_captures, cstr("__le__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__gt__"), py_func_new_bound(_object_gt_entry, self_captures, cstr("__gt__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__ge__"), py_func_new_bound(_object_ge_entry, self_captures, cstr("__ge__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__format__"), py_func_new_bound(_object_format_entry, self_captures, cstr("__format__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__getattribute__"), py_func_new_bound(_object_getattribute_entry, self_captures, cstr("__getattribute__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__setattr__"), py_func_new_bound(_object_setattr_entry, self_captures, cstr("__setattr__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__delattr__"), py_func_new_bound(_object_delattr_entry, self_captures, cstr("__delattr__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__sizeof__"), py_func_new_bound(_object_sizeof_entry, self_captures, cstr("__sizeof__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__getstate__"), py_func_new_bound(_object_getstate_entry, self_captures, cstr("__getstate__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__reduce__"), py_func_new_bound(_object_reduce_entry, self_captures, cstr("__reduce__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__reduce_ex__"), py_func_new_bound(_object_reduce_ex_entry, self_captures, cstr("__reduce_ex__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__dir__"), py_func_new_bound(_object_dir_entry, self_captures, cstr("__dir__"), null()), 0)
        status = status | _object_namespace_add(namespace, cstr("__init_subclass__"), py_func_new_bound(_object_init_subclass_entry, cls_captures, cstr("__init_subclass__"), null()), 1)
        status = status | _object_namespace_add(namespace, cstr("__subclasshook__"), py_func_new_bound(_object_subclasshook_entry, cls_captures, cstr("__subclasshook__"), null()), 1)
    if ptr_is_null(self_captures) == 0:
        py_decref(self_captures)
    if ptr_is_null(cls_captures) == 0:
        py_decref(cls_captures)
    root_class = _object_root()
    if ptr_is_null(root_class) == 0:
        status = status | _object_namespace_add(namespace, cstr("__new__"), _object_new_cached(root_class), 0)
    doc = cstr("The base class of the class hierarchy.\n\nWhen called, it accepts no arguments and returns a new featureless\ninstance that has no instance attributes and cannot be given any.\n")
    status = status | _object_namespace_add(namespace, cstr("__doc__"), py_str_new(doc, strlen(doc)), 0)
    if status != 0:
        py_decref(namespace)
        return _class_require_result(null(), cstr("object namespace"),
                                     cstr("object namespace construction failed"))
    return namespace


@c_abi_export("pcc_class_object_namespace")
def _object_namespace():
    """object's namespace, borrowed from its scheduler root, or NULL with an exception."""
    return _root_namespace(0)


def _root_namespace(of_type: int):
    """The namespace of object, or of type: borrowed from its scheduler root,
    built by the first call, NULL with an exception."""
    slot = global_addr("pcc_object_namespace")
    registered = global_addr("pcc_object_namespace_registered")
    if of_type != 0:
        slot = global_addr("pcc_type_namespace")
        registered = global_addr("pcc_type_namespace_registered")
    published = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(published) == 0:
        return published
    mutex = _object_namespace_mutex()
    if ptr_is_null(mutex) != 0 or pcc_mutex_lock(mutex) != 0:
        return _class_require_result(null(), cstr("object namespace"),
                                     cstr("object namespace lock failed"))
    published = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(published) == 0:
        pcc_mutex_unlock(mutex)
        return published
    if load_i32(registered, 0) == 0:
        handle = pcc_gc_scheduler_root_register_handle(slot)
        if ptr_is_null(handle) != 0:
            pcc_mutex_unlock(mutex)
            return _class_require_result(null(), cstr("object namespace"),
                                         cstr("object namespace root registration failed"))
        store_i32(registered, 0, 1)
    namespace = null()
    if of_type != 0:
        namespace = _type_namespace_build()
    else:
        namespace = _object_namespace_build()
    if ptr_is_null(namespace) != 0:
        pcc_mutex_unlock(mutex)
        return null()
    pcc_py_gc_minor_graph_lock()
    pcc_gc_store_root(slot, namespace)
    pcc_py_gc_minor_graph_unlock()
    py_decref(namespace)
    pcc_mutex_unlock(mutex)
    return pcc_gc_load_ptr(null(), slot)


@c_abi_export("pcc_class_object_member_name")
def _object_member_name(name) -> int:
    """Whether ``name`` is a key of object's namespace, without allocating.

    Every member is a dunder, so other names cost two byte loads; the
    attribute-miss paths ask this before any namespace or MRO work.
    """
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return 0
    return _names_contain(cstr(' __delattr__ __dir__ __doc__ __eq__ __format__ __ge__ __getattribute__ __getstate__ __gt__ __hash__ __init__ __init_subclass__ __le__ __lt__ __ne__ __new__ __reduce__ __reduce_ex__ __repr__ __setattr__ __sizeof__ __str__ __subclasshook__ '), name)


@c_abi_export("pcc_class_object_namespace_get")
def _object_namespace_get(name):
    """object's member ``name`` as a NEW reference, or NULL (absent or error)."""
    if _object_member_name(name) == 0:
        return null()
    namespace = _object_namespace()
    if ptr_is_null(namespace) != 0:
        return null()
    owned_key: int = 0
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return null()
        owned_key = 1
    value = py_dict_get(namespace, key)
    if owned_key != 0:
        py_decref(key)
    return value


@c_abi_export("pcc_class_names_contain")
def _names_contain(table, name) -> int:
    """Whether the space-delimited ``table`` lists ``name``."""
    length: int = strlen(name)
    found: int = 0
    pos: int = 0
    while found == 0 and load_i8(table, pos) != 0:
        if load_i8(table, pos) == 32:
            index: int = 0
            matches: int = 1
            while matches != 0 and index < length:
                if load_i8(table, pos + 1 + index) != load_i8(name, index):
                    matches = 0
                index = index + 1
            if matches != 0 and load_i8(table, pos + 1 + length) == 32:
                found = 1
        pos = pos + 1
    return found


def _builtin_type_names(tag: int):
    """CPython 3.15 vars(T) for the builtin types pcc keeps in MROs, without
    __sizeof__: object's own member measures each of them (py_obj_sizeof)."""
    if tag == PY_TYPE_STR:
        return cstr(' __add__ __contains__ __doc__ __eq__ __format__ __ge__ __getitem__ __getnewargs__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __mod__ __mul__ __ne__ __new__ __repr__ __rmod__ __rmul__ __str__ capitalize casefold center count encode endswith expandtabs find format format_map index isalnum isalpha isascii isdecimal isdigit isidentifier islower isnumeric isprintable isspace istitle isupper join ljust lower lstrip maketrans partition removeprefix removesuffix replace rfind rindex rjust rpartition rsplit rstrip split splitlines startswith strip swapcase title translate upper zfill ')
    if tag == PY_TYPE_TUPLE:
        return cstr(' __add__ __class_getitem__ __contains__ __doc__ __eq__ __ge__ __getitem__ __getnewargs__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __mul__ __ne__ __new__ __repr__ __rmul__ count index ')
    if tag == PY_TYPE_DICT:
        return cstr(' __class_getitem__ __contains__ __delitem__ __doc__ __eq__ __ge__ __getitem__ __gt__ __hash__ __init__ __ior__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __or__ __repr__ __reversed__ __ror__ __setitem__ clear copy fromkeys get items keys pop popitem setdefault update values ')
    if tag == PY_TYPE_LIST:
        return cstr(' __add__ __class_getitem__ __contains__ __delitem__ __doc__ __eq__ __ge__ __getitem__ __gt__ __hash__ __iadd__ __imul__ __init__ __iter__ __le__ __len__ __lt__ __mul__ __ne__ __new__ __repr__ __reversed__ __rmul__ __setitem__ append clear copy count extend index insert pop remove reverse sort ')
    if tag == PY_TYPE_SET:
        return cstr(' __and__ __class_getitem__ __contains__ __doc__ __eq__ __ge__ __gt__ __hash__ __iand__ __init__ __ior__ __isub__ __iter__ __ixor__ __le__ __len__ __lt__ __ne__ __new__ __or__ __rand__ __reduce__ __repr__ __ror__ __rsub__ __rxor__ __sub__ __xor__ add clear copy difference difference_update discard intersection intersection_update isdisjoint issubset issuperset pop remove symmetric_difference symmetric_difference_update union update ')
    if tag == PY_TYPE_PROPERTY:
        return cstr(' __delete__ __doc__ __get__ __init__ __isabstractmethod__ __name__ __new__ __set__ __set_name__ deleter fdel fget fset getter setter ')
    if tag == PY_TYPE_STATICMETHOD:
        return cstr(' __annotate__ __annotations__ __call__ __class_getitem__ __dict__ __doc__ __func__ __get__ __init__ __isabstractmethod__ __new__ __repr__ __wrapped__ ')
    if tag == PY_TYPE_CLASSMETHOD:
        return cstr(' __annotate__ __annotations__ __class_getitem__ __dict__ __doc__ __func__ __get__ __init__ __isabstractmethod__ __new__ __repr__ __wrapped__ ')
    return null()


def _builtin_exception_names(class_name):
    """CPython 3.15 vars(E) for a builtin exception class, by name."""
    if _names_contain(cstr(' ArithmeticError AssertionError BufferError BytesWarning DeprecationWarning EOFError EncodingWarning Exception FloatingPointError FutureWarning GeneratorExit ImportWarning IndexError KeyboardInterrupt LookupError MemoryError NotImplementedError OverflowError PendingDeprecationWarning PythonFinalizationError RecursionError ReferenceError ResourceWarning RuntimeError RuntimeWarning StopAsyncIteration SyntaxWarning SystemError TypeError UnicodeError UnicodeWarning UserWarning ValueError Warning ZeroDivisionError '), class_name) != 0:
        return cstr(' __doc__ __new__ ')
    if _names_contain(cstr(' BlockingIOError BrokenPipeError ChildProcessError ConnectionAbortedError ConnectionError ConnectionRefusedError ConnectionResetError FileExistsError FileNotFoundError ImportCycleError IndentationError InterruptedError IsADirectoryError ModuleNotFoundError NotADirectoryError PermissionError ProcessLookupError TabError TimeoutError UnboundLocalError _IncompleteInputError '), class_name) != 0:
        return cstr(' __doc__ ')
    if _names_contain(cstr(' UnicodeDecodeError UnicodeEncodeError UnicodeTranslateError '), class_name) != 0:
        return cstr(' __doc__ __init__ __new__ __str__ encoding end object reason start ')
    if _names_contain(cstr(' AttributeError '), class_name) != 0:
        return cstr(' __doc__ __getstate__ __init__ __reduce__ name obj ')
    if _names_contain(cstr(' BaseException '), class_name) != 0:
        return cstr(' __cause__ __context__ __dict__ __doc__ __init__ __new__ __reduce__ __repr__ __setstate__ __str__ __suppress_context__ __traceback__ add_note args with_traceback ')
    if _names_contain(cstr(' BaseExceptionGroup '), class_name) != 0:
        return cstr(' __class_getitem__ __doc__ __init__ __new__ __repr__ __str__ derive exceptions message split subgroup ')
    if _names_contain(cstr(' ExceptionGroup '), class_name) != 0:
        return cstr(' __doc__ __module__ __weakref__ ')
    if _names_contain(cstr(' ImportError '), class_name) != 0:
        return cstr(' __doc__ __init__ __reduce__ __repr__ __str__ msg name name_from path ')
    if _names_contain(cstr(' KeyError '), class_name) != 0:
        return cstr(' __doc__ __str__ ')
    if _names_contain(cstr(' NameError '), class_name) != 0:
        return cstr(' __doc__ __init__ name ')
    if _names_contain(cstr(' OSError '), class_name) != 0:
        return cstr(' __doc__ __init__ __new__ __reduce__ __str__ characters_written errno filename filename2 strerror ')
    if _names_contain(cstr(' StopIteration '), class_name) != 0:
        return cstr(' __doc__ __init__ value ')
    if _names_contain(cstr(' SyntaxError '), class_name) != 0:
        return cstr(' __doc__ __init__ __str__ _metadata end_lineno end_offset filename lineno msg offset print_file_and_line text ')
    if _names_contain(cstr(' SystemExit '), class_name) != 0:
        return cstr(' __doc__ __init__ code ')
    return null()


@c_abi_export("pcc_class_builtin_base_names")
def _builtin_base_names(m):
    """CPython's ``vars(T)`` names when MRO entry ``m`` is a builtin type, else NULL."""
    tag: int = py_builtin_type_class_tag(m)
    if tag == -6:
        # frozenset: set's namespace without the mutators and in-place ops.
        return cstr(' __and__ __class_getitem__ __contains__ __doc__ __eq__ __ge__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __or__ __rand__ __reduce__ __repr__ __ror__ __rsub__ __rxor__ __sub__ __xor__ copy difference intersection isdisjoint issubset issuperset symmetric_difference union ')
    if tag >= PY_TYPE_NONE:
        return _builtin_type_names(tag)
    exc_index: int = 0
    names = null()
    while ptr_is_null(names) != 0 and exc_index < 65:
        exception_class = load_ptr(global_addr("py_exc_classes"), exc_index * C_POINTER_SIZE)
        if ptr_is_null(exception_class) == 0 and ptr_eq(m, exception_class) != 0:
            class_name = load_ptr(m, PYCLASSOBJECT_NAME_OFFSET)
            if ptr_is_null(class_name) == 0:
                names = _builtin_exception_names(class_name)
            exc_index = 65
        exc_index = exc_index + 1
    return names


def _super_raise_builtin_gap(base_name, name):
    """super() reached a builtin base whose CPython namespace defines ``name``."""
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("super(): attribute '"))
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' of builtin base '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, base_name)
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' is not implemented natively"))
    return _super_raise_message(11, parts, 5)


# ---- builtin bases' namespaces ----------------------------------------------
# A builtin base answers attribute lookup and super() from its own CPython
# namespace (vars(T)) at its MRO position. Like object's, these namespaces
# live beside the class objects: internal dispatch (py_obj_str's exception
# branch, the dict-subclass storage hooks) must not take their members for
# user overrides. Index 0 is BaseException, 1 KeyError, 2 dict, 3 list, 4 set;
# 5 to 11 are the exceptions with members of their own
# (_exception_namespace_tag), 12 frozenset; 14 property, 15 staticmethod and
# 16 classmethod (py_descriptor_members); 18 to 20 UnicodeDecodeError,
# UnicodeEncodeError and UnicodeTranslateError. A name the CPython namespace
# defines and these lack stays an explicit gap.
@c_abi_export("pcc_class_builtin_namespace_names")
def _builtin_namespace_names(index: int):
    """The member names of native namespace ``index`` (space-delimited)."""
    if index >= _UNICODE_ERROR_NAMESPACE:
        return cstr(' __init__ __str__ ')
    if index >= _DESCRIPTOR_NAMESPACE:
        return pcc_descriptor_namespace_names(_descriptor_namespace_tag(index))
    if index == 0:
        return cstr(' __init__ __str__ __repr__ __reduce__ __setstate__ add_note with_traceback ')
    if index == 1:
        return cstr(' __str__ ')
    if index == 3:
        return cstr(' __init__ __repr__ __hash__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __iter__ __len__ __getitem__ __setitem__ __delitem__ __add__ __mul__ __rmul__ __contains__ __iadd__ __imul__ __reversed__ __class_getitem__ append clear copy count extend index insert pop remove reverse sort ')
    if index == 5:
        return cstr(' __init__ __str__ __reduce__ ')
    if index == 6:
        return cstr(' __init__ __str__ __repr__ __reduce__ ')
    if index == 7:
        return cstr(' __init__ __reduce__ __getstate__ ')
    if index == 8:
        return cstr(' __init__ ')
    if index == 9:
        return cstr(' __init__ __str__ ')
    if index == 10:
        return cstr(' __init__ ')
    if index == 11:
        return cstr(' __init__ ')
    if index == 4:
        return cstr(' __init__ __repr__ __hash__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __iter__ __len__ __contains__ __sub__ __rsub__ __and__ __rand__ __xor__ __rxor__ __or__ __ror__ __isub__ __iand__ __ixor__ __ior__ __class_getitem__ add clear copy discard difference difference_update intersection intersection_update isdisjoint issubset issuperset pop remove symmetric_difference symmetric_difference_update union update ')
    if index == 12:
        return cstr(' __hash__ __repr__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __iter__ __len__ __contains__ __sub__ __rsub__ __and__ __rand__ __xor__ __rxor__ __or__ __ror__ __class_getitem__ copy difference intersection isdisjoint issubset issuperset symmetric_difference union ')
    return cstr(' __init__ __getitem__ __setitem__ __delitem__ __contains__ __len__ __iter__ __reversed__ __repr__ __hash__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __or__ __ror__ __ior__ __class_getitem__ get keys values items pop popitem setdefault update clear copy fromkeys ')


def _descriptor_namespace_tag(index: int) -> int:
    if index == _DESCRIPTOR_NAMESPACE:
        return PY_TYPE_PROPERTY
    return PY_TYPE_STATICMETHOD if index == 15 else PY_TYPE_CLASSMETHOD


@c_abi_export("pcc_class_builtin_namespace_slot")
def _builtin_namespace_slot(index: int):
    if index >= _UNICODE_ERROR_NAMESPACE:
        return ptr_add(global_addr("pcc_unicode_error_namespaces"), (index - _UNICODE_ERROR_NAMESPACE) * C_POINTER_SIZE)
    if index >= _DESCRIPTOR_NAMESPACE:
        return ptr_add(global_addr("pcc_descriptor_namespaces"), (index - _DESCRIPTOR_NAMESPACE) * C_POINTER_SIZE)
    if index == 0:
        return global_addr("pcc_exception_namespace")
    if index == 1:
        return global_addr("pcc_keyerror_namespace")
    if index == 3:
        return global_addr("pcc_list_namespace")
    if index == 4:
        return global_addr("pcc_set_namespace")
    if index == 5:
        return global_addr("pcc_oserror_namespace")
    if index == 6:
        return global_addr("pcc_importerror_namespace")
    if index == 7:
        return global_addr("pcc_attributeerror_namespace")
    if index == 8:
        return global_addr("pcc_nameerror_namespace")
    if index == 9:
        return global_addr("pcc_syntaxerror_namespace")
    if index == 10:
        return global_addr("pcc_stopiteration_namespace")
    if index == 11:
        return global_addr("pcc_systemexit_namespace")
    if index == 12:
        return global_addr("pcc_frozenset_namespace")
    return global_addr("pcc_dict_namespace")


@c_abi_export("pcc_class_exception_namespace_tag")
def _exception_namespace_tag(index: int) -> int:
    """The tag of the builtin exception class with native namespace ``index``,
    which is its member family (py_exc_member_family) for one with members of
    its own; -1 when the namespace is no exception's."""
    if index == 0:
        return 0  # PY_EXC_BASE
    if index == 1:
        return 4  # PY_EXC_KEYERROR
    if index == 5:
        return 14  # PY_EXC_OSERROR
    if index == 6:
        return 20  # PY_EXC_IMPORTERROR
    if index == 7:
        return 6  # PY_EXC_ATTRIBUTEERROR
    if index == 8:
        return 10  # PY_EXC_NAMEERROR
    if index == 9:
        return 49  # PY_EXC_SYNTAXERROR
    if index == 10:
        return 8  # PY_EXC_STOPITERATION
    if index == 11:
        return 53  # PY_EXC_SYSTEMEXIT
    if index >= _UNICODE_ERROR_NAMESPACE:
        return 58 + index - _UNICODE_ERROR_NAMESPACE  # PY_EXC_UNICODEDECODEERROR
    return -1


@c_abi_export("pcc_class_builtin_namespace_index")
def _builtin_namespace_index(m) -> int:
    """Native namespace of builtin MRO entry ``m``, or -1."""
    if ptr_is_null(m) != 0:
        return -1
    index: int = 0
    while index <= _UNICODE_ERROR_NAMESPACE + 2:
        exception_tag: int = _exception_namespace_tag(index)
        # A class never made is no entry of any MRO.
        if exception_tag >= 0 and ptr_eq(m, py_exc_builtin_class_if_made(exception_tag)) != 0:
            return index
        index = _UNICODE_ERROR_NAMESPACE if index == 11 else index + 1
    if ptr_eq(m, global_load_ptr("pcc_type_cls_dict")) != 0:
        return 2
    return _container_namespace_index(m)


@c_abi_export("py_member_owner_class")
def py_member_owner_class(function):
    """BORROWED class whose native namespace holds ``function``, an unbound
    method; NULL when none does."""
    text = load_ptr(function, 72)
    if ptr_is_null(text) != 0:
        return null()
    key = py_str_new(text, strlen(text))
    if ptr_is_null(key) != 0:
        return null()
    owner = null()
    index: int = 0
    while index <= _UNICODE_ERROR_NAMESPACE + 2 and ptr_is_null(owner) != 0:
        namespace = null()
        if index == 17:
            namespace = pcc_gc_load_ptr(null(), global_addr("pcc_type_namespace"))
        elif index == 13:
            namespace = pcc_gc_load_ptr(null(), global_addr("pcc_object_namespace"))
        else:
            namespace = pcc_gc_load_ptr(null(), _builtin_namespace_slot(index))
        if ptr_is_null(namespace) == 0:
            held = py_dict_get(namespace, key)
            if ptr_eq(held, function) != 0:
                owner = _namespace_class(index)
            py_decref(held)
        index = index + 1
    py_decref(key)
    return owner


@c_abi_export("pcc_class_owns_function")
def pcc_class_owns_function(cls, function) -> int:
    """Whether the namespace of builtin class ``cls`` has ``function`` under
    its own name."""
    attrs = null()
    if ptr_is_null(cls) == 0:
        attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 0
    text = load_ptr(function, 72)
    key = py_str_new(text, strlen(text))
    if ptr_is_null(key) != 0:
        return 0
    held = py_dict_get(attrs, key)
    same: int = ptr_eq(held, function)
    if ptr_is_null(held) == 0:
        py_decref(held)
    py_decref(key)
    return same


def _namespace_class(index: int):
    if index == 17:
        return global_load_ptr("pcc_type_cls_type")
    if index == _DESCRIPTOR_NAMESPACE:
        return global_load_ptr("pcc_type_cls_property")
    if index == 15:
        return global_load_ptr("pcc_type_cls_staticmethod")
    if index == 16:
        return global_load_ptr("pcc_type_cls_classmethod")
    if index == 13:
        return global_load_ptr("py_object_root_cache")
    if index == 2:
        return global_load_ptr("pcc_type_cls_dict")
    if index == 3:
        return global_load_ptr("pcc_type_cls_list")
    if index == 4:
        return global_load_ptr("pcc_type_cls_set")
    if index == 12:
        return global_load_ptr("pcc_type_cls_frozenset")
    return py_exc_builtin_class_if_made(_exception_namespace_tag(index))


@c_abi_export("py_class_builtin_definer")
def py_class_builtin_definer(cls, name) -> int:
    """Who answers ``name`` along the MRO of ``cls``, a subclass of dict or of
    an exception: -1 for a class of the program, the tag of a builtin
    exception class, 0 for dict."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if _exception_answers(m, name) != 0:
            return _exception_namespace_tag(_builtin_namespace_index(m))
        if ptr_eq(m, global_load_ptr("pcc_type_cls_dict")) != 0 and _dict_defines(name) != 0:
            return 0
        if (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0 and _class_own_member(m, name) != 0:
            return -1
        index = index + 1
    return 0


@c_abi_export("py_class_exception_override")
def py_class_exception_override(cls, name) -> int:
    """Whether a class of the program defines ``name`` for exception class
    ``cls``, ahead of the builtin exception classes that have it."""
    return 1 if py_class_builtin_definer(cls, name) < 0 else 0


@c_abi_export("pcc_class_container_namespace_index")
def _container_namespace_index(m) -> int:
    """3 for the builtin list type object, 4 for set, 12 for frozenset, 14 for
    property, 15 for staticmethod, 16 for classmethod, else -1."""
    if ptr_is_null(m) != 0:
        return -1
    if ptr_eq(m, global_load_ptr("pcc_type_cls_list")) != 0:
        return 3
    if ptr_eq(m, global_load_ptr("pcc_type_cls_set")) != 0:
        return 4
    if ptr_eq(m, global_load_ptr("pcc_type_cls_frozenset")) != 0:
        return 12
    if ptr_eq(m, global_load_ptr("pcc_type_cls_property")) != 0:
        return _DESCRIPTOR_NAMESPACE
    if ptr_eq(m, global_load_ptr("pcc_type_cls_staticmethod")) != 0:
        return 15
    if ptr_eq(m, global_load_ptr("pcc_type_cls_classmethod")) != 0:
        return 16
    return -1


def _member_owner_name(owner, receiver, kind: int, held):
    # kind 2 is a classmethod: CPython names it by its class's qualified
    # name, which the caller releases from ``held``. A method
    # descriptor names itself ``<owner>.<name>`` when reached through the
    # instance or called unbound (through super() CPython names type(self)).
    if kind == 2 and _ptr_is_class(receiver):
        store_ptr(held, 0, _class_qualname(receiver))
        if ptr_is_null(load_ptr(held, 0)) == 0:
            return py_str_utf8(load_ptr(held, 0))
    if kind == 1:
        return owner
    return _object_type_name(receiver)


@c_abi_export("pcc_class_member_decimal")
def _member_decimal(buf, value: int):
    """``buf`` (24 bytes) holding ``value`` in decimal, NUL-terminated."""
    end: int = _object_decimal_append(buf, 0, value)
    store_i8(buf, end, 0)
    return buf


@c_abi_export("pcc_class_member_arity")
def _member_arity(owner, receiver, name, kind: int, expected: int, given: int,
                  keywords: int) -> int:
    """0 when a member call fits; else raise CPython's TypeError and return -1.

    ``kind`` 0 is a slot wrapper ("expected 1 argument, got 0", "__set__
    expected 2 arguments, got 1", "wrapper __eq__() takes no keyword
    arguments"); 1 a bound method descriptor and 2 a classmethod ("T.__format__()
    takes exactly one argument (0 given)", "C.__init_subclass__() takes no
    arguments (1 given)", "T.__format__() takes no keyword arguments").
    """
    if keywords == 0 and given == expected:
        return 0
    parts = stack_alloc(8 * C_POINTER_SIZE)
    expected_text = stack_alloc(24)
    given_text = stack_alloc(24)
    _member_decimal(expected_text, expected)
    _member_decimal(given_text, given)
    held = stack_alloc(C_POINTER_SIZE)
    store_ptr(held, 0, null())
    count: int = 0
    if keywords != 0:
        if kind == 0:
            store_ptr(parts, 0, cstr("wrapper "))
            store_ptr(parts, C_POINTER_SIZE, name)
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr("() takes no keyword arguments"))
            count = 3
        else:
            store_ptr(parts, 0, _member_owner_name(owner, receiver, kind, held))
            store_ptr(parts, C_POINTER_SIZE, cstr("."))
            store_ptr(parts, 2 * C_POINTER_SIZE, name)
            store_ptr(parts, 3 * C_POINTER_SIZE, cstr("() takes no keyword arguments"))
            count = 4
    elif kind == 0:
        if (_strs_eq(name, cstr("__setattr__")) != 0 or _strs_eq(name, cstr("__setitem__")) != 0
                or _strs_eq(name, cstr("__set__")) != 0):
            store_ptr(parts, 0, name)
            store_ptr(parts, C_POINTER_SIZE, cstr(" "))
            count = 2
        store_ptr(parts, count * C_POINTER_SIZE, cstr("expected "))
        store_ptr(parts, (count + 1) * C_POINTER_SIZE, expected_text)
        if expected == 1:
            store_ptr(parts, (count + 2) * C_POINTER_SIZE, cstr(" argument, got "))
        else:
            store_ptr(parts, (count + 2) * C_POINTER_SIZE, cstr(" arguments, got "))
        store_ptr(parts, (count + 3) * C_POINTER_SIZE, given_text)
        count = count + 4
    else:
        store_ptr(parts, 0, _member_owner_name(owner, receiver, kind, held))
        store_ptr(parts, C_POINTER_SIZE, cstr("."))
        store_ptr(parts, 2 * C_POINTER_SIZE, name)
        if expected == 0:
            store_ptr(parts, 3 * C_POINTER_SIZE, cstr("() takes no arguments ("))
        else:
            store_ptr(parts, 3 * C_POINTER_SIZE, cstr("() takes exactly one argument ("))
        store_ptr(parts, 4 * C_POINTER_SIZE, given_text)
        store_ptr(parts, 5 * C_POINTER_SIZE, cstr(" given)"))
        count = 6
    _super_raise_message(3, parts, count)
    if ptr_is_null(load_ptr(held, 0)) == 0:
        py_decref(load_ptr(held, 0))
    return -1


def _member_range_arity(owner, name, minimum: int, maximum: int, given: int,
                        keywords: int) -> int:
    """CPython's positional range check ("get expected at least 1 argument, got 0")."""
    if keywords == 0 and given >= minimum and given <= maximum:
        return 0
    parts = stack_alloc(8 * C_POINTER_SIZE)
    bound_text = stack_alloc(24)
    given_text = stack_alloc(24)
    _member_decimal(given_text, given)
    count: int = 0
    if keywords != 0:
        store_ptr(parts, 0, owner)
        store_ptr(parts, C_POINTER_SIZE, cstr("."))
        store_ptr(parts, 2 * C_POINTER_SIZE, name)
        store_ptr(parts, 3 * C_POINTER_SIZE, cstr("() takes no keyword arguments"))
        count = 4
    else:
        bound: int = minimum
        qualifier = cstr(" expected at least ")
        if given > maximum:
            bound = maximum
            qualifier = cstr(" expected at most ")
        if minimum == maximum:
            qualifier = cstr(" expected ")
        _member_decimal(bound_text, bound)
        store_ptr(parts, 0, name)
        store_ptr(parts, C_POINTER_SIZE, qualifier)
        store_ptr(parts, 2 * C_POINTER_SIZE, bound_text)
        if bound == 1:
            store_ptr(parts, 3 * C_POINTER_SIZE, cstr(" argument, got "))
        else:
            store_ptr(parts, 3 * C_POINTER_SIZE, cstr(" arguments, got "))
        store_ptr(parts, 4 * C_POINTER_SIZE, given_text)
        count = 5
    _super_raise_message(3, parts, count)
    return -1


def _member_call_given(slots) -> int:
    extra = load_ptr(slots, C_POINTER_SIZE)
    if ptr_is_null(extra) != 0:
        return 0
    return py_tuple_len(extra)


def _member_call_keywords(slots) -> int:
    kwargs = load_ptr(slots, 2 * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if py_dict_len(kwargs) != 0:
            return 1
    return 0


@c_abi_export("pcc_class_member_call_check")
def _member_call_check(slots, owner, name, kind: int, expected: int) -> int:
    return _member_arity(owner, load_ptr(slots, 0), name, kind, expected,
                         _member_call_given(slots), _member_call_keywords(slots))


@c_abi_export("pcc_class_member_receiver_error")
def _member_receiver_error(kind: int, owner, name, receiver):
    """CPython's descriptor TypeError for a receiver of the wrong type."""
    shown = py_obj_type_name(receiver)
    if ptr_is_null(shown) != 0:
        return null()
    parts = stack_alloc(7 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("descriptor '"))
    store_ptr(parts, C_POINTER_SIZE, name)
    if kind == 0:
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' requires a '"))
        store_ptr(parts, 3 * C_POINTER_SIZE, owner)
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' object but received a '"))
        store_ptr(parts, 5 * C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 6 * C_POINTER_SIZE, cstr("'"))
    else:
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' for '"))
        store_ptr(parts, 3 * C_POINTER_SIZE, owner)
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' objects doesn't apply to a '"))
        store_ptr(parts, 5 * C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 6 * C_POINTER_SIZE, cstr("' object"))
    _super_raise_message(3, parts, 7)
    py_decref(shown)
    return null()


@c_abi_export("pcc_class_member_tag")
def _member_tag(value) -> int:
    if ptr_is_null(value) != 0:
        return -1
    if is_tagged_int(value) != 0:
        return PY_TYPE_INT
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


# ---- BaseException and KeyError ----------------------------------------------
def _exception_member_receiver(slots, kind: int, name) -> int:
    """1 when slots[0] is an exception; else CPython's descriptor TypeError."""
    return _exception_receiver(slots, kind, 0, name)


def _exception_receiver(slots, kind: int, tag: int, name) -> int:
    """1 when slots[0] is an instance of builtin exception class ``tag``; else
    CPython's descriptor TypeError."""
    receiver = load_ptr(slots, 0)
    owner = py_exc_builtin_class(tag)
    if ptr_is_null(owner) != 0:
        return 0
    if (_member_tag(receiver) == PY_TYPE_EXC or _member_tag(receiver) >= PY_TYPE_CEXT_TAG_BASE
            or _ptr_is_instance(receiver)):
        if py_isinstance(receiver, owner) != 0:
            return 1
    if py_err_occurred() == 0:
        _member_receiver_error(kind, load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET), name, receiver)
    return 0


def _exception_init_call(args, tag: int):
    """``E.__init__(self, *args, **kwargs)`` of the builtin exception class E
    with ``tag``: it replaces ``args`` and sets E's members."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _exception_receiver(slots, 0, tag, cstr("__init__")) != 0:
        status: int = py_exc_init(load_ptr(slots, 0), tag, load_ptr(slots, C_POINTER_SIZE),
                                  load_ptr(slots, 2 * C_POINTER_SIZE))
        if status == 0:
            result = _object_new_ref(global_load_ptr("py_None"))
        elif py_err_occurred() == 0:
            py_raise_owned(py_exc_new(3, cstr("BaseException.__init__ requires an exception")))
    _object_call_release(slots)
    return result


def _exception_text_call(args, tag: int, repr_mode: int):
    """``E.__str__(self)``, or with ``repr_mode`` ``E.__repr__(self)``, of the
    builtin exception class E with ``tag``."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    name = cstr("__repr__") if repr_mode != 0 else cstr("__str__")
    if _exception_receiver(slots, 0, tag, name) != 0:
        owner = load_ptr(py_exc_builtin_class(tag), PYCLASSOBJECT_NAME_OFFSET)
        if _member_call_check(slots, owner, name, 0, 0) == 0:
            if repr_mode != 0:
                result = py_exc_family_repr(load_ptr(slots, 0), tag)
            else:
                result = py_exc_family_str(load_ptr(slots, 0), tag)
    _object_call_release(slots)
    return result


def _exception_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 0)


def _exception_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 0, 0)


def _exception_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 0, 1)


def _keyerror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 4, 0)


def _oserror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 14)


def _oserror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 14, 0)


def _importerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 20)


def _importerror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 20, 0)


def _importerror_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 20, 1)


def _attributeerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 6)


def _nameerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 10)


def _syntaxerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 49)


def _syntaxerror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 49, 0)


def _stopiteration_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 8)


def _systemexit_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 53)


def _decodeerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 58)


def _decodeerror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 58, 0)


def _encodeerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 59)


def _encodeerror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 59, 0)


def _translateerror_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_init_call(args, 60)


def _translateerror_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_text_call(args, 60, 0)


@c_abi_export("pcc_class_exception_add_note_entry")
def _exception_add_note_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # BaseException.add_note: a str note appended to __notes__, which it
    # creates as a list when the lookup raises AttributeError.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if (_exception_member_receiver(slots, 1, cstr("add_note")) != 0
            and _member_call_check(slots, cstr("BaseException"), cstr("add_note"), 1, 1) == 0):
        note = _object_call_arg(slots, 0)
        receiver = load_ptr(slots, 0)
        if _object_is_str(note) == 0:
            py_raise_argument_error(cstr("add_note() argument must be str, not "), note)
        else:
            # A builtin exception object keeps __notes__ in its dict.
            notes = py_obj_getattr(receiver, cstr("__notes__"))
            if ptr_is_null(notes) != 0:
                # A miss is NULL without an exception, or an AttributeError
                # (from __getattr__); any other error propagates.
                missing: int = 1
                if py_err_occurred() != 0:
                    missing = 0
                    current = py_current_exception()
                    attribute_error = py_exc_builtin_class(6)  # PY_EXC_ATTRIBUTEERROR
                    if (ptr_is_null(current) == 0 and ptr_is_null(attribute_error) == 0
                            and py_exc_matches(current, attribute_error) != 0):
                        py_clear_exception()
                        missing = 1
                if missing != 0:
                    created = py_list_new(0)
                    if ptr_is_null(created) == 0:
                        py_list_append(created, note)
                        if py_err_occurred() == 0 and py_obj_setattr(receiver, cstr("__notes__"), created) == 0:
                            result = _object_new_ref(global_load_ptr("py_None"))
                        py_decref(created)
            else:
                if _member_tag(notes) == PY_TYPE_LIST:
                    py_list_append(notes, note)
                    if py_err_occurred() == 0:
                        result = _object_new_ref(global_load_ptr("py_None"))
                else:
                    py_raise_owned(py_exc_new(3, cstr("Cannot add note: __notes__ is not a list")))
                py_decref(notes)
        py_decref(note)
    _object_call_release(slots)
    return result


def _exception_with_traceback_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # BaseException.with_traceback(tb): sets __traceback__, returns self.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if (_exception_member_receiver(slots, 1, cstr("with_traceback")) != 0
            and _member_call_check(slots, cstr("BaseException"), cstr("with_traceback"), 1, 1) == 0):
        traceback = _object_call_arg(slots, 0)
        if py_exc_state_setattr(load_ptr(slots, 0), cstr("__traceback__"), traceback) == 0:
            result = _object_new_ref(load_ptr(slots, 0))
        py_decref(traceback)
    _object_call_release(slots)
    return result


def _os_error_arguments(receiver, args):
    """The owned ``args`` of an OSError as its constructor takes them: with
    the file names that it took out of them."""
    state = py_exc_state(receiver)
    if ptr_is_null(state) != 0 or ptr_is_null(args) != 0 or py_tuple_len(args) != 2:
        return args
    none = global_load_ptr("py_None")
    filename = py_os_error_get_field(state, 3)
    filename2 = py_os_error_get_field(state, 4)
    result = args
    if ptr_is_null(filename) == 0 and ptr_eq(filename, none) == 0:
        count: int = 3 if ptr_is_null(filename2) != 0 or ptr_eq(filename2, none) != 0 else 5
        result = py_tuple_new(count)
        if ptr_is_null(result) == 0:
            index: int = 0
            while index < 2:
                item = py_tuple_get(args, index)
                py_tuple_set_item(result, index, item)
                py_decref(item)
                index = index + 1
            py_tuple_set_item(result, 2, filename)
            if count == 5:
                py_tuple_set_item(result, 3, none)
                py_tuple_set_item(result, 4, filename2)
        py_decref(args)
    if ptr_is_null(filename) == 0:
        py_decref(filename)
    if ptr_is_null(filename2) == 0:
        py_decref(filename2)
    return result


def _exception_state_member(receiver, state, name):
    """``state`` (owned) with member ``name`` of the exception unless it is
    None: a new dict for the first one. NULL on failure."""
    value = py_obj_getattr(receiver, name)
    if ptr_is_null(value) != 0:
        if ptr_is_null(state) == 0:
            py_decref(state)
        return null()
    if ptr_eq(value, global_load_ptr("py_None")) == 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) == 0:
            py_dict_set(state, key, value)
            py_decref(key)
    py_decref(value)
    if py_err_occurred() != 0:
        py_decref(state)
        return null()
    return state


# Numbers of exception classes, not type tags.
_ATTRIBUTE_ERROR = 6
_OS_ERROR = 14
_IMPORT_ERROR = 20


def _exception_state(receiver, tag: int):
    """NEW state of an exception for pickle: its instance dict with the
    members of ImportError or AttributeError, or None for none."""
    attributes = py_obj_getattr_maybe(receiver, cstr("__dict__"))
    if ptr_is_null(attributes) != 0 and py_err_occurred() != 0:
        return null()
    state = attributes
    if tag == _IMPORT_ERROR or tag == _ATTRIBUTE_ERROR:
        state = py_dict_new()
        if ptr_is_null(attributes) == 0:
            if ptr_is_null(state) == 0:
                py_dict_update(state, attributes)
            py_decref(attributes)
        if ptr_is_null(state) == 0:
            state = _exception_state_member(receiver, state, cstr("name"))
        if ptr_is_null(state) == 0 and tag == _IMPORT_ERROR:
            state = _exception_state_member(receiver, state, cstr("path"))
        if ptr_is_null(state) == 0 and tag == _IMPORT_ERROR:
            state = _exception_state_member(receiver, state, cstr("name_from"))
        if ptr_is_null(state) == 0 and tag == _ATTRIBUTE_ERROR:
            state = _exception_state_member(receiver, state, cstr("args"))
        if ptr_is_null(state) != 0:
            return null()
    if ptr_is_null(state) != 0:
        return _object_new_ref(global_load_ptr("py_None"))
    if py_dict_len(state) == 0:
        py_decref(state)
        return _object_new_ref(global_load_ptr("py_None"))
    return state


def _exception_reduction(receiver, tag: int):
    """NEW ``(type, args)``, or with a state ``(type, args, state)``, which
    AttributeError always has."""
    args = py_obj_getattr(receiver, cstr("args"))
    if tag == _OS_ERROR:
        args = _os_error_arguments(receiver, args)
    if ptr_is_null(args) != 0:
        return null()
    state = _exception_state(receiver, tag)
    if ptr_is_null(state) != 0:
        py_decref(args)
        return null()
    count: int = 3
    if tag != _ATTRIBUTE_ERROR and ptr_eq(state, global_load_ptr("py_None")) != 0:
        count = 2
    cls = py_type_builtin(receiver)
    result = py_tuple_new(count)
    if ptr_is_null(result) == 0 and ptr_is_null(cls) == 0:
        py_tuple_set_item(result, 0, cls)
        py_tuple_set_item(result, 1, args)
        if count == 3:
            py_tuple_set_item(result, 2, state)
    if ptr_is_null(cls) == 0:
        py_decref(cls)
    py_decref(args)
    py_decref(state)
    return result


def _exception_reduce_call(args, tag: int, name):
    """``E.__reduce__(self)`` or AttributeError's ``__getstate__(self)``."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _exception_receiver(slots, 1, tag, name) != 0:
        owner = load_ptr(py_exc_builtin_class(tag), PYCLASSOBJECT_NAME_OFFSET)
        if _member_call_check(slots, owner, name, 1, 0) == 0:
            if load_i8(name, 2) == 103:  # "__getstate__"
                result = _exception_state(load_ptr(slots, 0), tag)
            else:
                result = _exception_reduction(load_ptr(slots, 0), tag)
    _object_call_release(slots)
    return result


def _exception_reduce_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_reduce_call(args, 0, cstr("__reduce__"))


def _oserror_reduce_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_reduce_call(args, 14, cstr("__reduce__"))


def _importerror_reduce_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_reduce_call(args, 20, cstr("__reduce__"))


def _attributeerror_reduce_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_reduce_call(args, 6, cstr("__reduce__"))


def _attributeerror_getstate_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _exception_reduce_call(args, 6, cstr("__getstate__"))


def _exception_set_state(receiver, state) -> int:
    """``setattr(receiver, key, value)`` for each item of the dict ``state``;
    -1 on failure."""
    items = py_dict_items(state)
    if ptr_is_null(items) != 0:
        return -1
    failed: int = 0
    count: int = py_list_len(items)
    index: int = 0
    while failed == 0 and index < count:
        pair = py_list_getitem(items, index)
        key = py_tuple_get(pair, 0)
        value = py_tuple_get(pair, 1)
        text = _object_name_text(null(), key)
        if ptr_is_null(text) != 0 or py_obj_setattr(receiver, text, value) != 0 or py_err_occurred() != 0:
            failed = -1
        py_decref(key)
        py_decref(value)
        py_decref(pair)
        index = index + 1
    py_decref(items)
    return failed


def _exception_setstate_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """``BaseException.__setstate__(self, state)``."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if (_exception_member_receiver(slots, 1, cstr("__setstate__")) != 0
            and _member_call_check(slots, cstr("BaseException"), cstr("__setstate__"), 1, 1) == 0):
        state = _object_call_arg(slots, 0)
        failed: int = 0
        if ptr_eq(state, global_load_ptr("py_None")) == 0:
            storage = _dict_like_storage(state)
            if ptr_is_null(storage) != 0:
                py_raise_owned(py_exc_new(3, cstr("state is not a dictionary")))
                failed = -1
            else:
                failed = _exception_set_state(load_ptr(slots, 0), storage)
        py_decref(state)
        if failed == 0:
            result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


# ---- dict ---------------------------------------------------------------------
def _dict_member_storage(receiver, kind: int, name):
    """The dict a dict member acts on (borrowed): an exact dict itself or a
    dict subclass instance's item storage; NULL after CPython's TypeError."""
    tag: int = _member_tag(receiver)
    if tag == PY_TYPE_DICT:
        return receiver
    if _ptr_is_instance(receiver):
        cls = _object_receiver_class(receiver)
        if ptr_is_null(cls) == 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
            return py_dict_subclass_storage(receiver, 1)
    if py_err_occurred() == 0:
        _member_receiver_error(kind, cstr("dict"), name, receiver)
    return null()


def _dict_like_storage(value):
    """The item storage of an exact dict or dict subclass instance, else NULL."""
    tag: int = _member_tag(value)
    if tag == PY_TYPE_DICT:
        return value
    if _ptr_is_instance(value):
        cls = _object_receiver_class(value)
        if ptr_is_null(cls) == 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
            return py_dict_subclass_storage(value, 1)
    return null()


def _dict_update_from(storage, source, name) -> int:
    """dict_update_arg: the items of a mapping (a dict or an object with
    keys()) or an iterable of key/value pairs."""
    other = _dict_like_storage(source)
    if ptr_is_null(other) == 0:
        py_dict_update(storage, _dict_merge_source(source, other))
        return 0 if py_err_occurred() == 0 else -1
    if py_err_occurred() != 0:
        return -1
    return py_dict_update_object(storage, source)


def _dict_update_call(slots, name, maximum_error_name) -> int:
    """dict_update_common: at most one positional source, then the keywords."""
    given: int = _member_call_given(slots)
    if given > 1:
        return _member_range_arity(cstr("dict"), maximum_error_name, 0, 1, given, 0)
    # __init__ is a slot wrapper, update a method descriptor.
    storage = _dict_member_storage(load_ptr(slots, 0), 0 if _strs_eq(name, cstr("__init__")) != 0 else 1, name)
    if ptr_is_null(storage) != 0:
        return -1
    status: int = 0
    if given == 1:
        source = _object_call_arg(slots, 0)
        status = _dict_update_from(storage, source, name)
        py_decref(source)
    if status == 0 and _member_call_keywords(slots) != 0:
        py_dict_update(storage, load_ptr(slots, 2 * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            status = -1
    return status


def _dict_init_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _dict_update_call(slots, cstr("__init__"), cstr("dict")) == 0:
        result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


def _dict_update_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _dict_update_call(slots, cstr("update"), cstr("update")) == 0:
        result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


def _dict_key_error(key):
    py_raise_owned(py_exc_new_with_value(4, key))  # KeyError(key)
    return null()


def _dict_getitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # dict_subscript: a subclass's __missing__ answers a missing key.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("__getitem__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__getitem__"), 1, 1) == 0:
        key = _object_call_arg(slots, 0)
        receiver = load_ptr(slots, 0)
        if ptr_eq(storage, receiver) != 0:
            result = py_dict_getitem(storage, key)
        else:
            result = py_dict_subclass_getitem(receiver, key)
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_setitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, cstr("__setitem__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__setitem__"), 0, 2) == 0:
        key = _object_call_arg(slots, 0)
        value = _object_call_arg(slots, 1)
        py_dict_set(storage, key, value)
        if py_err_occurred() == 0:
            result = _object_new_ref(global_load_ptr("py_None"))
        py_decref(value)
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_delitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, cstr("__delitem__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__delitem__"), 0, 1) == 0:
        key = _object_call_arg(slots, 0)
        if py_dict_del(storage, key) < 0:
            if py_err_occurred() == 0:
                _dict_key_error(key)
        elif py_err_occurred() == 0:
            result = _object_new_ref(global_load_ptr("py_None"))
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_contains_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("__contains__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__contains__"), 1, 1) == 0:
        key = _object_call_arg(slots, 0)
        found: int = py_dict_contains(storage, key)
        if py_err_occurred() == 0:
            result = py_bool_from_bit(1 if found != 0 else 0)
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_len_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, cstr("__len__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__len__"), 0, 0) == 0:
        result = py_int_from_i64(py_dict_len(storage))
    _object_call_release(slots)
    return result


def _dict_iter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, cstr("__iter__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__iter__"), 0, 0) == 0:
        result = py_obj_iter(storage)
    _object_call_release(slots)
    return result


def _dict_reversed_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("__reversed__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__reversed__"), 1, 0) == 0:
        result = py_obj_reversed(storage)
    _object_call_release(slots)
    return result


def _dict_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, cstr("__repr__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__repr__"), 0, 0) == 0:
        result = py_obj_repr(storage)
    _object_call_release(slots)
    return result


def _dict_compare(args, name, negate: int):
    # dict_richcompare: equality with another dict, NotImplemented otherwise.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, name)
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), name, 0, 1) == 0:
        other_value = _object_call_arg(slots, 0)
        other = _dict_like_storage(other_value)
        if ptr_is_null(other) != 0:
            if py_err_occurred() == 0:
                result = _object_new_ref(global_load_ptr("py_NotImplemented"))
        else:
            equal: int = py_obj_eq(storage, other)
            if equal >= 0 and py_err_occurred() == 0:
                if negate != 0:
                    equal = 1 if equal == 0 else 0
                result = py_bool_from_bit(1 if equal != 0 else 0)
        py_decref(other_value)
    _object_call_release(slots)
    return result


def _dict_eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_compare(args, cstr("__eq__"), 0)


def _dict_ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_compare(args, cstr("__ne__"), 1)


def _dict_order(args, name):
    # dict defines the orderings only to answer NotImplemented.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, name)
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), name, 0, 1) == 0:
        result = _object_new_ref(global_load_ptr("py_NotImplemented"))
    _object_call_release(slots)
    return result


def _dict_lt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_order(args, cstr("__lt__"))


def _dict_le_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_order(args, cstr("__le__"))


def _dict_gt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_order(args, cstr("__gt__"))


def _dict_ge_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_order(args, cstr("__ge__"))


def _dict_merge_source(value, storage):
    """What merging ``value`` reads (borrowed): its item storage, or the
    instance itself, by keys() and [], if its class has its own __iter__."""
    if _ptr_is_instance(value):
        cls = _object_receiver_class(value)
        if ptr_is_null(cls) == 0 and ptr_is_null(py_class_lookup(cls, cstr("__iter__"))) == 0:
            return value
    return storage


def _dict_copy_of(storage):
    """A NEW exact dict with ``storage``'s items."""
    fresh = py_dict_new()
    if ptr_is_null(fresh) == 0:
        py_dict_update(fresh, storage)
        if py_err_occurred() != 0:
            py_decref(fresh)
            fresh = null()
    return fresh


@c_abi_export("pcc_dict_copy_of_receiver")
def _dict_copy_of_receiver(receiver, storage):
    """dict.copy of ``receiver``, which is the dict ``storage`` or keeps it."""
    return _dict_copy_of(_dict_merge_source(receiver, storage))


def _dict_union(args, name, reflected: int):
    # dict_or / dict_ror: a new exact dict, the left operand's items first.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, name)
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), name, 0, 1) == 0:
        other_value = _object_call_arg(slots, 0)
        other = _dict_like_storage(other_value)
        if ptr_is_null(other) != 0:
            if py_err_occurred() == 0:
                result = _object_new_ref(global_load_ptr("py_NotImplemented"))
        else:
            first = _dict_merge_source(load_ptr(slots, 0), storage)
            second = _dict_merge_source(other_value, other)
            if reflected != 0:
                swapped = first
                first = second
                second = swapped
            result = _dict_copy_of(first)
            if ptr_is_null(result) == 0:
                py_dict_update(result, second)
                if py_err_occurred() != 0:
                    py_decref(result)
                    result = null()
        py_decref(other_value)
    _object_call_release(slots)
    return result


def _dict_or_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_union(args, cstr("__or__"), 0)


def _dict_ror_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_union(args, cstr("__ror__"), 1)


def _dict_ior_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # dict_ior: update in place from a mapping or pairs, return self.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 0, cstr("__ior__"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("__ior__"), 0, 1) == 0:
        source = _object_call_arg(slots, 0)
        if _dict_update_from(storage, source, cstr("__ior__")) == 0:
            result = _object_new_ref(load_ptr(slots, 0))
        py_decref(source)
    _object_call_release(slots)
    return result


def _dict_get_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("get"))
    if ptr_is_null(storage) == 0 and _member_range_arity(cstr("dict"), cstr("get"), 1, 2,
                                                         _member_call_given(slots),
                                                         _member_call_keywords(slots)) == 0:
        key = _object_call_arg(slots, 0)
        default = global_load_ptr("py_None")
        owned_default: int = 0
        if _member_call_given(slots) == 2:
            default = _object_call_arg(slots, 1)
            owned_default = 1
        result = py_dict_get_default(storage, key, default)
        if owned_default != 0:
            py_decref(default)
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_setdefault_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("setdefault"))
    if ptr_is_null(storage) == 0 and _member_range_arity(cstr("dict"), cstr("setdefault"), 1, 2,
                                                         _member_call_given(slots),
                                                         _member_call_keywords(slots)) == 0:
        key = _object_call_arg(slots, 0)
        result = py_dict_get(storage, key)
        if ptr_is_null(result) != 0 and py_err_occurred() == 0:
            if _member_call_given(slots) == 2:
                result = _object_call_arg(slots, 1)
            else:
                result = _object_new_ref(global_load_ptr("py_None"))
            py_dict_set(storage, key, result)
            if py_err_occurred() != 0:
                py_decref(result)
                result = null()
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_pop_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("pop"))
    if ptr_is_null(storage) == 0 and _member_range_arity(cstr("dict"), cstr("pop"), 1, 2,
                                                         _member_call_given(slots),
                                                         _member_call_keywords(slots)) == 0:
        key = _object_call_arg(slots, 0)
        result = py_dict_take(storage, key)
        if ptr_is_null(result) != 0 and py_err_occurred() == 0:
            if _member_call_given(slots) == 2:
                result = _object_call_arg(slots, 1)
            else:
                _dict_key_error(key)
        py_decref(key)
    _object_call_release(slots)
    return result


def _dict_popitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("popitem"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("popitem"), 1, 0) == 0:
        if py_dict_len(storage) == 0:
            py_raise_owned(py_exc_new_with_value(4, py_str_new(cstr("popitem(): dictionary is empty"), 30)))
        else:
            result = py_dict_popitem(storage)
    _object_call_release(slots)
    return result


def _dict_view(args, name, which: int):
    # ``which`` is py_dict_view.py's kind: 0 keys, 1 values, 2 items.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, name)
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), name, 1, 0) == 0:
        result = py_dict_view_new(storage, which)
    _object_call_release(slots)
    return result


def _dict_keys_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_view(args, cstr("keys"), 0)


def _dict_values_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_view(args, cstr("values"), 1)


def _dict_items_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _dict_view(args, cstr("items"), 2)


def _dict_clear_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("clear"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("clear"), 1, 0) == 0:
        py_dict_clear(storage)
        if py_err_occurred() == 0:
            result = _object_new_ref(global_load_ptr("py_None"))
    _object_call_release(slots)
    return result


def _dict_copy_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # dict.copy on a subclass instance returns an exact dict.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    storage = _dict_member_storage(load_ptr(slots, 0), 1, cstr("copy"))
    if ptr_is_null(storage) == 0 and _member_call_check(slots, cstr("dict"), cstr("copy"), 1, 0) == 0:
        result = _dict_copy_of_receiver(load_ptr(slots, 0), storage)
    _object_call_release(slots)
    return result


# ---- construction and lookup ----------------------------------------------------
def _dict_fromkeys_fill(target, source, value) -> int:
    """``target[key] = value`` for each key of ``source``; -1 with the error."""
    iterator = py_obj_iter(source)
    if ptr_is_null(iterator) != 0:
        return -1
    status: int = 1
    while status == 1:
        key = py_obj_iter_next(iterator)
        if ptr_is_null(key) != 0:
            status = 0
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) != 0:
                    py_clear_exception()
                else:
                    status = -1
        else:
            py_obj_setitem(target, key, value)
            py_decref(key)
            if py_err_occurred() != 0:
                status = -1
    py_decref(iterator)
    return status


def _dict_fromkeys_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """dict.fromkeys for the class the descriptor bound: a subclass is made
    by cls() and filled by its own __setitem__."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    given: int = _member_call_given(slots)
    if _member_range_arity(cstr("dict"), cstr("fromkeys"), 1, 2, given, _member_call_keywords(slots)) == 0:
        source = _object_call_arg(slots, 0)
        value = null()
        if given == 2:
            value = _object_call_arg(slots, 1)
        else:
            value = _object_new_ref(global_load_ptr("py_None"))
        cls = load_ptr(slots, 0)
        if ptr_eq(cls, global_load_ptr("pcc_type_cls_dict")) != 0:
            result = py_dict_fromkeys(source, value)
        else:
            empty = py_tuple_new(0)
            result = py_obj_call(cls, empty, null())
            py_decref(empty)
            if ptr_is_null(result) == 0 and _dict_fromkeys_fill(result, source, value) != 0:
                py_decref(result)
                result = null()
        py_decref(value)
        py_decref(source)
    _object_call_release(slots)
    return result


def _class_getitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """``cls.__class_getitem__(key)`` of a builtin generic type and of the
    classes derived from it: types.GenericAlias(cls, key)."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    cls = load_ptr(slots, 0)
    if _member_call_check(slots, _super_class_name(cls), cstr("__class_getitem__"), 2, 1) == 0:
        key = _object_call_arg(slots, 0)
        result = py_generic_alias_new(cls, key)
        py_decref(key)
    _object_call_release(slots)
    return result


@c_abi_export("pcc_class_generic_member")
def _generic_member(cls):
    """``cls.__class_getitem__``, NEW, when ``cls`` is or derives from a
    builtin generic type without a native namespace of its own; else NULL,
    without an exception."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    found: int = 0
    while found == 0 and index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(m) == 0 and (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            found = _names_contain(cstr(' tuple memoryview slice enumerate staticmethod classmethod generator coroutine async_generator ReferenceType BaseExceptionGroup '), _super_class_name(m))
        index = index + 1
    if found == 0:
        return null()
    captures = _object_member_captures(cstr("cls"))
    if ptr_is_null(captures) != 0:
        return null()
    function = py_func_new_bound(_class_getitem_entry, captures, cstr("__class_getitem__"), null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return null()
    bound = py_instance_bind_method(function, cls, cstr("__class_getitem__"))
    py_decref(function)
    return bound


def _exception_namespace_fill(namespace, index: int, captures) -> int:
    """Add the members of the exceptions with members of their own."""
    if index == 5:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_oserror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_oserror_str_entry, captures, cstr("__str__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__reduce__"), py_func_new_bound(_oserror_reduce_entry, captures, cstr("__reduce__"), null()), 0))
    if index == 6:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_importerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_importerror_str_entry, captures, cstr("__str__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_importerror_repr_entry, captures, cstr("__repr__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__reduce__"), py_func_new_bound(_importerror_reduce_entry, captures, cstr("__reduce__"), null()), 0))
    if index == 7:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_attributeerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__reduce__"), py_func_new_bound(_attributeerror_reduce_entry, captures, cstr("__reduce__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__getstate__"), py_func_new_bound(_attributeerror_getstate_entry, captures, cstr("__getstate__"), null()), 0))
    if index == 8:
        return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_nameerror_init_entry, captures, cstr("__init__"), null()), 0)
    if index == 9:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_syntaxerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_syntaxerror_str_entry, captures, cstr("__str__"), null()), 0))
    if index == 10:
        return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_stopiteration_init_entry, captures, cstr("__init__"), null()), 0)
    if index == 11:
        return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_systemexit_init_entry, captures, cstr("__init__"), null()), 0)
    if index == _UNICODE_ERROR_NAMESPACE:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_decodeerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_decodeerror_str_entry, captures, cstr("__str__"), null()), 0))
    if index == _UNICODE_ERROR_NAMESPACE + 1:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_encodeerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_encodeerror_str_entry, captures, cstr("__str__"), null()), 0))
    return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_translateerror_init_entry, captures, cstr("__init__"), null()), 0)
            | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_translateerror_str_entry, captures, cstr("__str__"), null()), 0))


def _builtin_namespace_build(index: int):
    """A NEW dict of native namespace ``index``'s members."""
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        return null()
    # Each entry appears directly in py_func_new_bound so the port compiler
    # passes its code address (a function value through a helper would be
    # boxed as an object).
    captures = _object_member_captures(cstr("self"))
    cls_captures = _object_member_captures(cstr("cls"))
    status: int = 0
    if ptr_is_null(captures) != 0 or ptr_is_null(cls_captures) != 0:
        status = -1
    else:
        if index == 0:
            status = status | _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_exception_init_entry, captures, cstr("__init__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_exception_str_entry, captures, cstr("__str__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_exception_repr_entry, captures, cstr("__repr__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__reduce__"), py_func_new_bound(_exception_reduce_entry, captures, cstr("__reduce__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__setstate__"), py_func_new_bound(_exception_setstate_entry, captures, cstr("__setstate__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("add_note"), py_func_new_bound(_exception_add_note_entry, captures, cstr("add_note"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("with_traceback"), py_func_new_bound(_exception_with_traceback_entry, captures, cstr("with_traceback"), null()), 0)
        elif index == 1:
            status = status | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_keyerror_str_entry, captures, cstr("__str__"), null()), 0)
        elif index == 3 or index == 4 or index == 12:
            status = status | _container_namespace_fill(namespace, index, captures)
        elif _exception_namespace_tag(index) >= 0:
            status = status | _exception_namespace_fill(namespace, index, captures)
        elif index >= _DESCRIPTOR_NAMESPACE:
            status = pcc_descriptor_namespace_fill(namespace, _descriptor_namespace_tag(index), captures)
        else:
            status = status | _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_dict_init_entry, captures, cstr("__init__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__getitem__"), py_func_new_bound(_dict_getitem_entry, captures, cstr("__getitem__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__setitem__"), py_func_new_bound(_dict_setitem_entry, captures, cstr("__setitem__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__delitem__"), py_func_new_bound(_dict_delitem_entry, captures, cstr("__delitem__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__contains__"), py_func_new_bound(_dict_contains_entry, captures, cstr("__contains__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__len__"), py_func_new_bound(_dict_len_entry, captures, cstr("__len__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__iter__"), py_func_new_bound(_dict_iter_entry, captures, cstr("__iter__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__reversed__"), py_func_new_bound(_dict_reversed_entry, captures, cstr("__reversed__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_dict_repr_entry, captures, cstr("__repr__"), null()), 0)
            unhashable = global_load_ptr("py_None")
            py_incref(unhashable)
            status = status | _object_namespace_add(namespace, cstr("__hash__"), unhashable, 0)
            status = status | _object_namespace_add(namespace, cstr("__eq__"), py_func_new_bound(_dict_eq_entry, captures, cstr("__eq__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__ne__"), py_func_new_bound(_dict_ne_entry, captures, cstr("__ne__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__lt__"), py_func_new_bound(_dict_lt_entry, captures, cstr("__lt__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__le__"), py_func_new_bound(_dict_le_entry, captures, cstr("__le__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__gt__"), py_func_new_bound(_dict_gt_entry, captures, cstr("__gt__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__ge__"), py_func_new_bound(_dict_ge_entry, captures, cstr("__ge__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__or__"), py_func_new_bound(_dict_or_entry, captures, cstr("__or__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__ror__"), py_func_new_bound(_dict_ror_entry, captures, cstr("__ror__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__ior__"), py_func_new_bound(_dict_ior_entry, captures, cstr("__ior__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("get"), py_func_new_bound(_dict_get_entry, captures, cstr("get"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("keys"), py_func_new_bound(_dict_keys_entry, captures, cstr("keys"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("values"), py_func_new_bound(_dict_values_entry, captures, cstr("values"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("items"), py_func_new_bound(_dict_items_entry, captures, cstr("items"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("pop"), py_func_new_bound(_dict_pop_entry, captures, cstr("pop"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("popitem"), py_func_new_bound(_dict_popitem_entry, captures, cstr("popitem"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("setdefault"), py_func_new_bound(_dict_setdefault_entry, captures, cstr("setdefault"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("update"), py_func_new_bound(_dict_update_entry, captures, cstr("update"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("clear"), py_func_new_bound(_dict_clear_entry, captures, cstr("clear"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("copy"), py_func_new_bound(_dict_copy_entry, captures, cstr("copy"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("fromkeys"), py_func_new_bound(_dict_fromkeys_entry, cls_captures, cstr("fromkeys"), null()), 1)
        if index == 2 or index == 3 or index == 4 or index == 12:
            status = status | _object_namespace_add(namespace, cstr("__class_getitem__"), py_func_new_bound(_class_getitem_entry, cls_captures, cstr("__class_getitem__"), null()), 1)
    if ptr_is_null(captures) == 0:
        py_decref(captures)
    if ptr_is_null(cls_captures) == 0:
        py_decref(cls_captures)
    if status == 0 and index == 2:
        status = pcc_inherited_members_note(namespace, PY_TYPE_DICT)
    elif status == 0 and index == 3:
        status = pcc_inherited_members_note(namespace, PY_TYPE_LIST)
    elif status == 0 and index == 4:
        status = pcc_inherited_members_note(namespace, PY_TYPE_SET)
    elif status == 0 and index == 12:
        status = pcc_inherited_members_note(namespace, _FROZENSET_CLASS_TAG)
    elif status == 0 and _exception_namespace_tag(index) >= 0:
        status = pcc_inherited_initializer_note(namespace, _exception_namespace_tag(index))
    if status != 0:
        py_decref(namespace)
        return _class_require_result(null(), cstr("builtin namespace"),
                                     cstr("builtin namespace construction failed"))
    return namespace


@c_abi_export("pcc_class_builtin_namespace")
def _builtin_namespace(index: int):
    """Native namespace ``index``, borrowed from its scheduler root, or NULL."""
    slot = _builtin_namespace_slot(index)
    published = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(published) == 0:
        return published
    mutex = _object_namespace_mutex()
    if ptr_is_null(mutex) != 0 or pcc_mutex_lock(mutex) != 0:
        return _class_require_result(null(), cstr("builtin namespace"),
                                     cstr("builtin namespace lock failed"))
    published = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(published) == 0:
        pcc_mutex_unlock(mutex)
        return published
    bit: int = 1 << index
    registered: int = load_i32(global_addr("pcc_builtin_namespaces_registered"), 0)
    if (registered & bit) == 0:
        handle = pcc_gc_scheduler_root_register_handle(slot)
        if ptr_is_null(handle) != 0:
            pcc_mutex_unlock(mutex)
            return _class_require_result(null(), cstr("builtin namespace"),
                                         cstr("builtin namespace root registration failed"))
        store_i32(global_addr("pcc_builtin_namespaces_registered"), 0, registered | bit)
    namespace = _builtin_namespace_build(index)
    if ptr_is_null(namespace) != 0:
        pcc_mutex_unlock(mutex)
        return null()
    pcc_py_gc_minor_graph_lock()
    pcc_gc_store_root(slot, namespace)
    pcc_py_gc_minor_graph_unlock()
    py_decref(namespace)
    pcc_mutex_unlock(mutex)
    return pcc_gc_load_ptr(null(), slot)


@c_abi_export("pcc_class_builtin_namespace_get")
def _builtin_namespace_get(index: int, name):
    """Member ``name`` of native namespace ``index`` as a NEW reference, or NULL."""
    if index == 3 or index == 4 or index == 12:
        # A published list/set/frozenset namespace is immutable and contains
        # all its advertised members. Probe it directly for hits and misses.
        # Before publication, a miss must not allocate the namespace.
        published = pcc_gc_load_ptr(null(), _builtin_namespace_slot(index))
        if ptr_is_null(published) == 0:
            found = stack_alloc(C_POINTER_SIZE)
            store_ptr(found, 0, null())
            status: int = pcc_dict_get_name_bytes(published, name, strlen(name), found)
            if status >= 0:
                return load_ptr(found, 0)
    if _names_contain(_builtin_namespace_names(index), name) == 0:
        return null()
    if (index >= _DESCRIPTOR_NAMESPACE and index < _UNICODE_ERROR_NAMESPACE
            and pcc_descriptor_is_attribute(name) != 0):
        return pcc_class_slot_member(_namespace_class(index), name)
    namespace = _builtin_namespace(index)
    if ptr_is_null(namespace) != 0:
        return null()
    owned_key: int = 0
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return null()
        owned_key = 1
    value = py_dict_get(namespace, key)
    if owned_key != 0:
        py_decref(key)
    return value


@c_abi_export("pcc_class_builtin_mro_member")
def _builtin_mro_member(cls, name, include_type: int):
    """A NEW member of the first builtin base along ``cls``'s MRO whose native
    namespace has ``name``, or NULL. ``include_type`` also looks at ``cls``
    itself being a builtin type (class attribute access such as
    ``dict.get``)."""
    if not _ptr_is_class(cls):
        return null()
    if include_type != 0:
        if ptr_eq(cls, global_load_ptr("pcc_type_cls_dict")) != 0:
            return _builtin_namespace_get(2, name)
        # Direct access on the type (e.g. list.__contains__) must find
        # the same descriptor that an inherited lookup sees in the MRO.
        container_index: int = _container_namespace_index(cls)
        if container_index >= 0:
            return _builtin_namespace_get(container_index, name)
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        return _builtin_namespace_get(2, name)
    if (flags & 16777216) == 0 and include_type == 0:
        return null()
    # BaseException has every name that the others have, but for one.
    if _names_contain(_builtin_namespace_names(0), name) == 0 and strcmp(name, cstr("__getstate__")) != 0:
        return null()
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    found = null()
    index: int = 0
    while ptr_is_null(found) != 0 and py_err_occurred() == 0 and index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            namespace_index: int = _builtin_namespace_index(m)
            if _exception_namespace_tag(namespace_index) >= 0:
                found = _builtin_namespace_get(namespace_index, name)
        index = index + 1
    return found


@c_abi_export("py_dict_namespace_member")
def py_dict_namespace_member(name):
    """dict's native member ``name`` as a NEW unbound function, or NULL."""
    if ptr_is_null(name) != 0:
        return null()
    return _builtin_namespace_get(2, name)


# ---- list, set and frozenset subclasses ------------------------------------
# A class deriving from the builtin list, set or frozenset, or from property,
# staticmethod or classmethod, keeps that type object in its MRO (PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS). _class_lookup_in_mro answers
# its entry from the native namespaces built here, so user definitions earlier
# in the MRO win, and super(), the class call's __init__, attribute access and
# every special-method protocol find list's and set's own members. An instance
# keeps its container in the appended payload slot, as a dict subclass keeps
# its items; frozenset.__new__ stores its frozen set there. A member acts on an
# exact list, set or frozenset receiver as well; anything
# else gets CPython's descriptor TypeError.
def _container_type_name(tag: int):
    if tag == PY_TYPE_LIST:
        return cstr("list")
    if tag == _FROZENSET_CLASS_TAG:
        return cstr("frozenset")
    return cstr("set")


@c_abi_export("pcc_class_has_container_base")
def _class_has_container_base(cls, tag: int) -> int:
    """Whether ``cls``'s MRO holds the builtin list (``tag`` LIST), set,
    frozenset (_FROZENSET_CLASS_TAG), property, staticmethod or classmethod."""
    if ptr_is_null(cls) != 0:
        return 0
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS) == 0:
        return 0
    wanted: int = 3 if tag == PY_TYPE_LIST else 4
    if tag == _FROZENSET_CLASS_TAG:
        wanted = 12
    elif tag == PY_TYPE_PROPERTY:
        wanted = _DESCRIPTOR_NAMESPACE
    elif tag == PY_TYPE_STATICMETHOD:
        wanted = 15
    elif tag == PY_TYPE_CLASSMETHOD:
        wanted = 16
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    found: int = 0
    index: int = 0
    while found == 0 and index < n_mro:
        if _container_namespace_index(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))) == wanted:
            found = 1
        index = index + 1
    return found


def _container_storage(inst, tag: int, create: int):
    """The list, set or frozenset (borrowed) a container subclass instance
    holds, made empty on first use when ``create``; NULL otherwise."""
    cls = _object_receiver_class(inst)
    if ptr_is_null(cls) != 0:
        return null()
    slot = _instance_builtin_payload_slot(inst, cls)
    if ptr_is_null(slot) != 0:
        return null()
    storage = pcc_gc_load_ptr(inst, slot)
    if ptr_is_null(storage) == 0 or create == 0:
        return storage
    if tag == PY_TYPE_LIST:
        fresh = py_list_new(0)
    elif tag == _FROZENSET_CLASS_TAG:
        fresh = py_frozenset_new()
    else:
        fresh = py_set_new()
    if ptr_is_null(fresh) != 0:
        return null()
    # Another thread may have stored one first; the slot then keeps that one.
    cls = _object_receiver_class(inst)
    pcc_gc_store_field_ptr_if_empty(inst, _instance_builtin_payload_slot(inst, cls), fresh)
    py_decref(fresh)
    return pcc_gc_load_ptr(inst, _instance_builtin_payload_slot(inst, cls))


@c_abi_export("py_class_keeps_builtin_items")
def py_class_keeps_builtin_items(cls, pairs: int) -> int:
    """1 when ``cls``, a dict (``pairs``) or list subclass, yields and takes
    its items as the builtin does: ``items`` and ``__setitem__``, or
    ``__iter__`` and ``append``, are the builtin's own."""
    if pairs != 0:
        return _builtin_member_kept(cls, 2, cstr("items")) & _builtin_member_kept(cls, 2, cstr("__setitem__"))
    return _builtin_member_kept(cls, 3, cstr("__iter__")) & _builtin_member_kept(cls, 3, cstr("append"))


def _builtin_member_kept(cls, namespace_index: int, name) -> int:
    attribute = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(attribute) == 0:
        py_decref(attribute)
        return 0
    found = _class_lookup_in_mro(cls, name)
    if ptr_is_null(found) != 0:
        return 1  # dict's members come after this search (_dict_defines)
    own = _builtin_namespace_get(namespace_index, name)
    if ptr_is_null(own) == 0:
        py_decref(own)
    return 1 if ptr_eq(found, own) != 0 else 0


@c_abi_export("py_container_subclass_storage")
def py_container_subclass_storage(value, tag: int):
    """The list or set (borrowed) behind an instance of a subclass of the
    builtin with ``tag``, created on first use; NULL for anything else. The
    set of a frozenset subclass is a frozenset."""
    if not _ptr_is_instance(value):
        return null()
    if _class_has_container_base(_object_receiver_class(value), tag) != 0:
        return _container_storage(value, tag, 1)
    if tag == PY_TYPE_SET and _class_has_container_base(_object_receiver_class(value), _FROZENSET_CLASS_TAG) != 0:
        return _container_storage(value, _FROZENSET_CLASS_TAG, 1)
    return null()


def _container_like(value, tag: int):
    """``value`` itself when it is an exact list/set (``tag``), the storage of
    a subclass instance, else NULL without an exception."""
    if tag == _FROZENSET_CLASS_TAG and _member_tag(value) == PY_TYPE_SET and py_set_is_frozen(value) != 0:
        return value
    if _member_tag(value) == tag:
        return value
    return py_container_subclass_storage(value, tag)


# ---- list and dict as the C API sees them ------------------------------------
# PyList_Check and PyDict_Check are true for subclass instances, and the
# PyList_* / PyDict_* calls then act on the list or dict the instance holds,
# as CPython's act on the instance's own list or dict storage.
@c_abi_export("py_list_check")
def py_list_check(value) -> int:
    """Whether ``value`` is an exact list or an instance of a list subclass."""
    if _member_tag(value) == PY_TYPE_LIST:
        return 1
    if not _ptr_is_instance(value):
        return 0
    return _class_has_container_base(_object_receiver_class(value), PY_TYPE_LIST)


@c_abi_export("py_list_payload")
def py_list_payload(value):
    """The list ``value`` stands for, borrowed: an exact list itself or the
    list a list subclass instance holds (made on first use); NULL for
    anything else. An immediate view, as py_tuple_payload."""
    return _container_like(value, PY_TYPE_LIST)


@c_abi_export("py_set_payload")
def py_set_payload(value):
    """The set or frozenset ``value`` stands for, as in py_list_payload."""
    return _container_like(value, PY_TYPE_SET)


@c_abi_export("py_dict_check")
def py_dict_check(value) -> int:
    """Whether ``value`` is an exact dict or an instance of a dict subclass."""
    if _member_tag(value) == PY_TYPE_DICT:
        return 1
    if not _ptr_is_instance(value):
        return 0
    cls = _object_receiver_class(value)
    if ptr_is_null(cls) != 0:
        return 0
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        return 1
    return 0


@c_abi_export("py_dict_payload")
def py_dict_payload(value):
    """The dict ``value`` stands for, borrowed: an exact dict itself or a
    dict subclass instance's item storage (made on first use); NULL for
    anything else. An immediate view, as py_tuple_payload."""
    return _dict_like_storage(value)


def _container_member_kind(tag: int, name) -> int:
    """Slot wrapper (0) or method descriptor (1) in the list/set namespace."""
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return 1
    if _strs_eq(name, cstr("__hash__")) != 0:
        return 0
    if tag == PY_TYPE_LIST:
        if _strs_eq(name, cstr("__getitem__")) != 0 or _strs_eq(name, cstr("__reversed__")) != 0:
            return 1
    elif _strs_eq(name, cstr("__contains__")) != 0:
        return 1
    return 0


def _container_member_storage(receiver, tag: int, owner, name):
    """The container a member acts on (borrowed); NULL after CPython's
    descriptor TypeError for any other receiver."""
    storage = _container_like(receiver, tag)
    if py_err_occurred() != 0:
        return storage
    if ptr_is_null(storage) == 0 and (tag != PY_TYPE_SET or py_set_is_frozen(storage) == 0):
        return storage
    _member_receiver_error(_container_member_kind(tag, name), owner, name, receiver)
    return null()


def _container_not_implemented():
    result = global_load_ptr("py_NotImplemented")
    py_incref(result)
    return result


def _container_bool(value: int):
    if value < 0:
        return null()
    return py_bool_from_bit(1 if value != 0 else 0)


@c_abi_export("py_list_contains_member")
def py_list_contains_member(receiver, item):
    """Two positional arguments to list.__contains__, owned by the caller."""
    storage = _container_member_storage(receiver, PY_TYPE_LIST, cstr("list"), cstr("__contains__"))
    if ptr_is_null(storage) != 0:
        return null()
    found: int = py_obj_contains(storage, item)
    if py_err_occurred() != 0:
        return null()
    return _container_bool(found)


def _container_compare(storage, other, tag: int, op: int):
    """list/set rich comparison: NotImplemented for another kind of operand.
    A set and a frozenset compare as sets."""
    other_storage = _container_like(other, PY_TYPE_LIST if tag == PY_TYPE_LIST else PY_TYPE_SET)
    if ptr_is_null(other_storage) != 0:
        if py_err_occurred() != 0:
            return null()
        return _container_not_implemented()
    if op == 0:
        return _container_bool(py_obj_lt(storage, other_storage))
    if op == 1:
        return _container_bool(py_obj_le(storage, other_storage))
    if op == 2:
        return _container_bool(py_obj_eq(storage, other_storage))
    if op == 3:
        equal: int = py_obj_eq(storage, other_storage)
        if equal < 0:
            return null()
        return py_bool_from_bit(1 if equal == 0 else 0)
    if op == 4:
        return _container_bool(py_obj_gt(storage, other_storage))
    return _container_bool(py_obj_ge(storage, other_storage))


def _container_set_binary(storage, other, op: int, reflected: int):
    """set's | & - ^ with another set or frozenset; NotImplemented otherwise."""
    other_storage = _container_like(other, PY_TYPE_SET)
    if ptr_is_null(other_storage) != 0:
        if py_err_occurred() != 0:
            return null()
        return _container_not_implemented()
    left = storage
    right = other_storage
    if reflected != 0:
        left = other_storage
        right = storage
    if op == 6:
        return py_obj_or(left, right)
    if op == 7:
        return py_obj_and(left, right)
    if op == 1:
        return py_obj_sub(left, right)
    return py_obj_xor(left, right)


def _container_set_repr(receiver, storage):
    """set_repr for a subclass: ``Name({...})``, or ``Name()`` when empty."""
    shown = py_obj_type_name(receiver)
    if ptr_is_null(shown) != 0:
        return null()
    inner = null()
    inner_len: int = 0
    inner_start: int = 0
    if py_obj_len(storage) != 0:
        inner = py_obj_repr(storage)
        if ptr_is_null(inner) != 0:
            py_decref(shown)
            return null()
        inner_len = load_i64(inner, PYSTROBJECT_BYTE_LEN_OFFSET)
        if py_set_is_frozen(storage) != 0:
            # The storage shows as frozenset({...}).
            inner_start = 10
            inner_len = inner_len - 11
    shown_len: int = load_i64(shown, PYSTROBJECT_BYTE_LEN_OFFSET)
    total: int = shown_len + inner_len + 2
    buf = malloc(total + 1)
    result = null()
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(9, cstr("set repr allocation failed")))
    else:
        memcpy(buf, py_str_utf8(shown), shown_len)
        store_i8(buf, shown_len, 40)  # (
        if inner_len > 0:
            memcpy(ptr_add(buf, shown_len + 1), ptr_add(py_str_utf8(inner), inner_start), inner_len)
        store_i8(buf, shown_len + 1 + inner_len, 41)  # )
        store_i8(buf, total, 0)
        result = py_str_new(buf, total)
        free(buf)
    if ptr_is_null(inner) == 0:
        py_decref(inner)
    py_decref(shown)
    return result


# A resolved list/set descriptor owns the receiver, its plain storage
# and the original immutable positional tuple. Only this second dispatch
# on the storage is redundant. Arity errors and keywords stay with the
# ordinary method, as do lookups on the subclass itself.
_MEMBER_LIST_APPEND = 1
_MEMBER_LIST_EXTEND = 2
_MEMBER_SET_ADD = 3
_SET_ALGEBRA_UPDATE = 3
define_global_i32("pcc_member_update_inputs", -3)
define_global_i32("pcc_member_update_result", 1)


def _container_update(storage, args):
    """The same variadic kernel as a bound set.update, with its original args."""
    inputs = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(inputs, 0, storage)
    store_ptr(inputs, C_POINTER_SIZE, args)
    store_ptr(inputs, 2 * C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_member_update_inputs"), inputs)
    result = stack_alloc(C_POINTER_SIZE)
    store_ptr(result, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_member_update_result"), result)
    status: int = py_set_call_method_slots(
        inputs, _SET_ALGEBRA_UPDATE, ptr_add(inputs, C_POINTER_SIZE), ptr_add(inputs, 2 * C_POINTER_SIZE), result,
    )
    pcc_gc_frame_leave(result)
    pcc_gc_frame_leave(inputs)
    if status != 0:
        return null()
    return pcc_gc_take_slot(result)


def _container_mutation(storage, slots, operation: int):
    first = _object_call_arg(slots, 0)
    if operation == _MEMBER_LIST_APPEND:
        py_list_append(storage, first)
    elif operation == _MEMBER_LIST_EXTEND:
        # A subclass and its backing list have different addresses. For
        # self-extension the list kernel must see the same list twice so
        # it copies the original extent once, without a live iterator.
        if ptr_eq(first, load_ptr(slots, 0)) != 0:
            py_list_extend(storage, storage)
        else:
            py_list_extend(storage, first)
    else:
        py_set_add(storage, first)
    py_decref(first)
    if py_err_occurred() != 0:
        return null()
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


def _container_delegate(storage, name, slots):
    """``storage.name(*args, **kwargs)`` through the container's own method."""
    if _strs_eq(name, cstr("sort")) != 0:
        return _list_sort_call_abi(storage, load_ptr(slots, C_POINTER_SIZE),
                                   load_ptr(slots, 2 * C_POINTER_SIZE))
    if _member_call_keywords(slots) == 0:
        tag: int = _member_tag(storage)
        count: int = _member_call_given(slots)
        if tag == PY_TYPE_LIST and count == 1:
            if _strs_eq(name, cstr("append")) != 0:
                return _container_mutation(storage, slots, _MEMBER_LIST_APPEND)
            if _strs_eq(name, cstr("extend")) != 0:
                return _container_mutation(storage, slots, _MEMBER_LIST_EXTEND)
        elif tag == PY_TYPE_SET and py_set_is_frozen(storage) == 0:
            if count == 1 and _strs_eq(name, cstr("add")) != 0:
                return _container_mutation(storage, slots, _MEMBER_SET_ADD)
            if _strs_eq(name, cstr("update")) != 0 and ptr_is_null(load_ptr(slots, C_POINTER_SIZE)) == 0:
                return _container_update(storage, load_ptr(slots, C_POINTER_SIZE))
    method = py_obj_getattr(storage, name)
    if ptr_is_null(method) != 0:
        return null()
    kwargs = load_ptr(slots, 2 * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and py_dict_len(kwargs) == 0:
        kwargs = null()
    result = py_obj_call(method, load_ptr(slots, C_POINTER_SIZE), kwargs)
    py_decref(method)
    return result


def _container_reversed(storage):
    """list.__reversed__: an iterator over the items, last first."""
    copy_method = py_obj_getattr(storage, cstr("copy"))
    if ptr_is_null(copy_method) != 0:
        return null()
    empty = py_tuple_new(0)
    copied = null()
    if ptr_is_null(empty) == 0:
        copied = py_obj_call(copy_method, empty, null())
    py_decref(copy_method)
    result = null()
    if ptr_is_null(copied) == 0:
        reverse_method = py_obj_getattr(copied, cstr("reverse"))
        if ptr_is_null(reverse_method) == 0:
            done = py_obj_call(reverse_method, empty, null())
            py_decref(reverse_method)
            if ptr_is_null(done) == 0:
                py_decref(done)
                result = py_obj_iter(copied)
        py_decref(copied)
    if ptr_is_null(empty) == 0:
        py_decref(empty)
    return result


def _class_has_method_entry(cls, name) -> int:
    """Whether the method table of the class itself has ``name``."""
    # Another thread's class write may move the method table.
    guarded: int = 1 if pcc_gc_counts_alone() == 0 else 0
    if guarded != 0:
        pcc_py_gc_minor_graph_lock()
    index: int = _class_method_alias_index(cls, name)
    if guarded != 0:
        pcc_py_gc_minor_graph_unlock()
    return 1 if index >= 0 else 0


@c_abi_export("pcc_class_inherits_container_method")
def _inherits_container_method(cls, name) -> int:
    """A miss must cover both compiled methods and later assignments."""
    if _class_has_method_entry(cls, name) != 0:
        return 0
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 1
    found = stack_alloc(C_POINTER_SIZE)
    store_ptr(found, 0, null())
    status: int = pcc_dict_get_name_bytes(attrs, name, strlen(name), found)
    if status > 0:
        py_decref(load_ptr(found, 0))
    # A dictionary that needs a rich comparison keeps the general call.
    return 1 if status == 0 else 0


def _tag_has_value(tag: int) -> int:
    """Whether instances of the builtin class with ``tag`` have a value or
    items of their own."""
    return 1 if (tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX
                 or tag == PY_TYPE_STR or tag == PY_TYPE_BYTES
                 or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_SET
                 or tag == _FROZENSET_CLASS_TAG or tag == PY_TYPE_BYTEARRAY) else 0


@c_abi_export("pcc_class_builtin_allocates")
def _class_builtin_allocates(cls) -> int:
    """1 when a builtin base with a value or items of its own, or an
    exception, comes before the program class whose ``__new__`` a lookup finds:
    that base's own is used. A builtin class with ``__new__`` in its method
    table is found by a lookup."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    if (count > 0 and ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, (count - 1) * C_POINTER_SIZE)),
                             global_load_ptr("py_object_root_cache")) != 0):
        count = count - 1
    # The class, the base and a program class after it. Two bases with values
    # cannot meet, so the last class is no such base either.
    if count < 3:
        return 0
    if _tag_has_value(py_builtin_type_class_tag(
            pcc_gc_load_ptr(cls, ptr_add(mro, (count - 1) * C_POINTER_SIZE)))) != 0:
        return 0
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) != 0:
            return 0
        tag: int = py_builtin_type_class_tag(owner)
        if (_tag_has_value(tag) != 0
                or (tag == -2 and (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0
                    and pcc_class_is_builtin_exception(owner) != 0)):
            return 1 if _class_has_method_entry(owner, cstr("__new__")) == 0 else 0
        if _inherits_container_method(owner, cstr("__new__")) == 0:
            return 0
        index = index + 1
    return 0


def _direct_builtin_parent(cls):
    """The sole base before object, with an ordinary metaclass and no other thread."""
    if pcc_gc_counts_alone() == 0:
        return null()
    meta = _metaclass(cls)
    if ptr_is_null(meta) == 0 and py_builtin_type_class_tag(meta) != PY_TYPE_CLASS:
        return null()
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    if count != 2 and count != 3:
        return null()
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    if ptr_eq(pcc_gc_load_ptr(cls, mro), cls) == 0:
        return null()
    if count == 3 and ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, 2 * C_POINTER_SIZE)),
                             global_load_ptr("py_object_root_cache")) == 0:
        return null()
    return pcc_gc_load_ptr(cls, ptr_add(mro, C_POINTER_SIZE))


@c_abi_export("pcc_class_number_constructor")
def _number_constructor(cls):
    """Borrow a direct numeric subclass's current class-body __new__.

    The method table alone cannot rule out a later assignment. Decline on
    an override or any lookup that might call user code. The ordinary class
    call then performs that lookup once.
    """
    parent = _direct_builtin_parent(cls)
    if (ptr_is_null(parent) != 0 or (ptr_eq(parent, global_load_ptr("pcc_type_cls_int")) == 0
                                    and ptr_eq(parent, global_load_ptr("pcc_type_cls_float")) == 0)):
        return null()
    name = cstr("__new__")
    method = _own_method(cls, name)
    if _member_tag(method) != PY_TYPE_FUNC:
        return null()
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) == 0:
        found = stack_alloc(C_POINTER_SIZE)
        store_ptr(found, 0, null())
        status: int = pcc_dict_get_name_bytes(attrs, name, 7, found)
        if status < 0:
            return null()
        if status > 0:
            value = load_ptr(found, 0)
            selected = value
            if _member_tag(value) == PY_TYPE_STATICMETHOD:
                selected = pcc_gc_load_ptr(value, ptr_add(value, PYSTATICMETHODOBJECT_FUNC_OFFSET))
            same: int = 1 if ptr_eq(selected, method) != 0 else 0
            py_decref(value)
            if same == 0:
                return null()
    return method


def _inherited_binary_storage(receiver, other, tag: int, name):
    """Borrow an initialized payload only after live builtin selection.

    An exact RHS cannot be a strict subclass of the receiver. For a sole
    direct builtin parent with an immutable published namespace, absence
    from both parts of the subclass dictionary selects that parent's
    method. Do not allocate a namespace, initialize storage, or run a
    descriptor on a miss. The caller roots both inputs through the kernel.
    """
    if _member_tag(other) != tag or py_err_occurred() != 0 or py_obj_call_context_is_deferred() != 0:
        return null()
    kind: int = _member_tag(receiver)
    if (kind != PY_TYPE_INSTANCE and kind < PY_TYPE_USER_CLASS_START
            or kind >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(kind) != 0):
        return null()
    cls = _object_receiver_class(receiver)
    if ptr_is_null(cls) != 0:
        return null()
    index: int = _container_namespace_index(_direct_builtin_parent(cls))
    if tag == PY_TYPE_LIST:
        if index != 3:
            return null()
    elif index != 4 and index != 12:
        return null()
    if (ptr_is_null(pcc_gc_load_ptr(null(), _builtin_namespace_slot(index))) != 0
            or _inherits_container_method(cls, name) == 0):
        return null()
    return _container_storage(receiver, tag, 0)


@c_abi_export("py_obj_add_list_rhs")
def py_obj_add_list_rhs(receiver, other):
    storage = _inherited_binary_storage(receiver, other, PY_TYPE_LIST, cstr("__add__"))
    if ptr_is_null(storage) != 0:
        return py_obj_add(receiver, other)
    return py_obj_add(storage, other)


@c_abi_export("py_obj_or_set_rhs")
def py_obj_or_set_rhs(receiver, other):
    storage = _inherited_binary_storage(receiver, other, PY_TYPE_SET, cstr("__or__"))
    if ptr_is_null(storage) != 0:
        return py_obj_or(receiver, other)
    return py_obj_or(storage, other)


def _container_clear(storage, tag: int) -> int:
    if tag == PY_TYPE_LIST:
        py_list_clear(storage)
    else:
        py_set_clear(storage)
    return -1 if py_err_occurred() != 0 else 0


def _program_allocates(instance) -> int:
    """Whether a ``__new__`` of the program made ``instance``."""
    cls = _object_receiver_class(instance)
    if ptr_is_null(cls) != 0:
        return 0
    assigned = py_class_new_override(cls)
    if ptr_is_null(assigned) == 0:
        py_decref(assigned)
        return 1
    return 1 if ptr_is_null(py_class_lookup(cls, cstr("__new__"))) == 0 and _class_builtin_allocates(cls) == 0 else 0


def _new_takes_keywords(slots, tag: int) -> int:
    """list.__init__ leaves its keywords to a ``__new__`` of the program."""
    return _program_allocates(load_ptr(slots, 0)) if tag == PY_TYPE_LIST else 0


def _container_init(storage, tag: int, owner, slots):
    """list.__init__ / set.__init__: clear, then take an optional iterable."""
    if _member_call_keywords(slots) != 0 and _new_takes_keywords(slots, tag) == 0:
        parts = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(parts, 0, owner)
        store_ptr(parts, C_POINTER_SIZE, cstr("() takes no keyword arguments"))
        return _super_raise_message(3, parts, 2)
    given: int = _member_call_given(slots)
    if given > 1:
        parts = stack_alloc(4 * C_POINTER_SIZE)
        if tag == PY_TYPE_SET:
            # set names the class of the instance.
            cls = _object_receiver_class(load_ptr(slots, 0))
            if ptr_is_null(cls) == 0:
                owner = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        store_ptr(parts, 0, owner)
        store_ptr(parts, C_POINTER_SIZE, cstr(" expected at most 1 argument, got "))
        number = stack_alloc(24)
        store_ptr(parts, 2 * C_POINTER_SIZE, _member_decimal(number, given))
        return _super_raise_message(3, parts, 3)
    if _container_clear(storage, tag) != 0:
        return null()
    if given == 1:
        if tag == PY_TYPE_LIST:
            return _container_mutation(storage, slots, _MEMBER_LIST_EXTEND)
        return _container_update(storage, load_ptr(slots, C_POINTER_SIZE))
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


def _container_member_apply(slots, receiver, storage, tag: int, owner, name):
    if _strs_eq(name, cstr("__init__")) != 0:
        return _container_init(storage, tag, owner, slots)
    is_dunder: int = 1 if load_i8(name, 0) == 95 and load_i8(name, 1) == 95 else 0
    if is_dunder == 0:
        return _container_delegate(storage, name, slots)
    expected: int = 1
    if (_strs_eq(name, cstr("__len__")) != 0 or _strs_eq(name, cstr("__iter__")) != 0
            or _strs_eq(name, cstr("__repr__")) != 0 or _strs_eq(name, cstr("__reversed__")) != 0
            or _strs_eq(name, cstr("__hash__")) != 0):
        expected = 0
    elif _strs_eq(name, cstr("__setitem__")) != 0:
        expected = 2
    if _member_call_check(slots, owner, name, _container_member_kind(tag, name), expected) != 0:
        return null()
    if expected == 0:
        if _strs_eq(name, cstr("__len__")) != 0:
            return py_int_from_i64(py_obj_len(storage))
        if _strs_eq(name, cstr("__iter__")) != 0:
            return py_obj_iter(storage)
        if _strs_eq(name, cstr("__reversed__")) != 0:
            return _container_reversed(storage)
        if _strs_eq(name, cstr("__hash__")) != 0:
            return py_int_from_i64(py_frozenset_hash(storage))
        if tag != PY_TYPE_LIST:
            return _container_set_repr(receiver, storage)
        return py_obj_repr(storage)
    first = _object_call_arg(slots, 0)
    result = null()
    if expected == 2:
        second = _object_call_arg(slots, 1)
        # The user-level forms raise where the primitives return silently.
        if py_obj_assign_subscript(storage, first, second) == 0 and py_err_occurred() == 0:
            result = global_load_ptr("py_None")
            py_incref(result)
        py_decref(second)
    elif _strs_eq(name, cstr("__contains__")) != 0:
        result = _container_bool(py_obj_contains(storage, first))
    elif _strs_eq(name, cstr("__getitem__")) != 0:
        result = py_obj_subscript(storage, first)
    elif _strs_eq(name, cstr("__delitem__")) != 0:
        if py_obj_delete_subscript(storage, first) == 0 and py_err_occurred() == 0:
            result = global_load_ptr("py_None")
            py_incref(result)
    elif _strs_eq(name, cstr("__lt__")) != 0:
        result = _container_compare(storage, first, tag, 0)
    elif _strs_eq(name, cstr("__le__")) != 0:
        result = _container_compare(storage, first, tag, 1)
    elif _strs_eq(name, cstr("__eq__")) != 0:
        result = _container_compare(storage, first, tag, 2)
    elif _strs_eq(name, cstr("__ne__")) != 0:
        result = _container_compare(storage, first, tag, 3)
    elif _strs_eq(name, cstr("__gt__")) != 0:
        result = _container_compare(storage, first, tag, 4)
    elif _strs_eq(name, cstr("__ge__")) != 0:
        result = _container_compare(storage, first, tag, 5)
    elif tag == PY_TYPE_LIST:
        if _strs_eq(name, cstr("__add__")) != 0:
            other_storage = _container_like(first, PY_TYPE_LIST)
            if ptr_is_null(other_storage) == 0:
                result = py_obj_add(storage, other_storage)
            elif py_err_occurred() == 0:
                # list_concat: 'can only concatenate list (not "int") to list'
                shown = py_obj_type_name(first)
                if ptr_is_null(shown) == 0:
                    parts = stack_alloc(3 * C_POINTER_SIZE)
                    store_ptr(parts, 0, cstr("can only concatenate list (not \""))
                    store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
                    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("\") to list"))
                    _super_raise_message(3, parts, 3)
                    py_decref(shown)
        elif _strs_eq(name, cstr("__mul__")) != 0 or _strs_eq(name, cstr("__rmul__")) != 0:
            result = py_sequence_times(storage, first)
        else:
            # __iadd__ extends with any iterable, __imul__ repeats in place;
            # both answer the receiver itself.
            done = null()
            if _strs_eq(name, cstr("__iadd__")) != 0:
                done = _container_delegate(storage, cstr("extend"), slots)
            elif py_sequence_repeat_in_place(storage, first, 1) == 0:
                done = storage
                py_incref(done)
            if ptr_is_null(done) == 0:
                py_decref(done)
                result = receiver
                py_incref(result)
    else:
        op: int = -1
        reflected: int = 0
        inplace: int = 0
        if _strs_eq(name, cstr("__or__")) != 0:
            op = 6
        elif _strs_eq(name, cstr("__ror__")) != 0:
            op = 6
            reflected = 1
        elif _strs_eq(name, cstr("__ior__")) != 0:
            op = 6
            inplace = 1
        elif _strs_eq(name, cstr("__and__")) != 0:
            op = 7
        elif _strs_eq(name, cstr("__rand__")) != 0:
            op = 7
            reflected = 1
        elif _strs_eq(name, cstr("__iand__")) != 0:
            op = 7
            inplace = 1
        elif _strs_eq(name, cstr("__sub__")) != 0:
            op = 1
        elif _strs_eq(name, cstr("__rsub__")) != 0:
            op = 1
            reflected = 1
        elif _strs_eq(name, cstr("__isub__")) != 0:
            op = 1
            inplace = 1
        elif _strs_eq(name, cstr("__xor__")) != 0:
            op = 8
        elif _strs_eq(name, cstr("__rxor__")) != 0:
            op = 8
            reflected = 1
        elif _strs_eq(name, cstr("__ixor__")) != 0:
            op = 8
            inplace = 1
        if op < 0:
            result = _container_delegate(storage, name, slots)
        elif inplace == 0:
            result = _container_set_binary(storage, first, op, reflected)
        else:
            other_storage = _container_like(first, PY_TYPE_SET)
            if ptr_is_null(other_storage) != 0:
                if py_err_occurred() == 0:
                    result = _container_not_implemented()
            else:
                done = py_obj_inplace_op(storage, other_storage, op)
                if ptr_is_null(done) == 0:
                    py_decref(done)
                    result = receiver
                    py_incref(result)
    py_decref(first)
    return result


def _container_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """One list or set member; ``captures`` holds its name and owner tag."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    name_obj = py_tuple_get(captures, 0)
    tag_obj = py_tuple_get(captures, 1)
    result = null()
    if ptr_is_null(name_obj) == 0 and ptr_is_null(tag_obj) == 0:
        tag: int = py_int_value_i64(tag_obj)
        name = py_str_utf8(name_obj)
        owner = _container_type_name(tag)
        receiver = load_ptr(slots, 0)
        storage = _container_member_storage(receiver, tag, owner, name)
        if ptr_is_null(storage) == 0:
            result = _container_member_apply(slots, receiver, storage, tag, owner, name)
    if ptr_is_null(tag_obj) == 0:
        py_decref(tag_obj)
    if ptr_is_null(name_obj) == 0:
        py_decref(name_obj)
    _object_call_release(slots)
    return result


def _container_member_add(namespace, signature_captures, tag: int, name) -> int:
    """Register ``name`` (a static cstr) as a list/set member."""
    inner = py_tuple_new(2)
    wrapper = py_tuple_new(2)
    status: int = -1
    if ptr_is_null(inner) == 0 and ptr_is_null(wrapper) == 0:
        key = py_str_new(name, strlen(name))
        tag_obj = py_int_from_i64(tag)
        signature = py_tuple_get(signature_captures, 1)
        if ptr_is_null(key) == 0 and ptr_is_null(tag_obj) == 0 and ptr_is_null(signature) == 0:
            py_tuple_set_item(inner, 0, key)
            py_tuple_set_item(inner, 1, tag_obj)
            py_tuple_set_item(wrapper, 0, inner)
            py_tuple_set_item(wrapper, 1, signature)
            status = _object_namespace_add(namespace, name, py_func_new_bound(
                _container_member_entry, wrapper, name, null()), 0)
        if ptr_is_null(signature) == 0:
            py_decref(signature)
        if ptr_is_null(tag_obj) == 0:
            py_decref(tag_obj)
        if ptr_is_null(key) == 0:
            py_decref(key)
    if ptr_is_null(wrapper) == 0:
        py_decref(wrapper)
    if ptr_is_null(inner) == 0:
        py_decref(inner)
    return status


def _frozenset_namespace_fill(namespace, captures) -> int:
    tag: int = _FROZENSET_CLASS_TAG
    status: int = _container_member_add(namespace, captures, tag, cstr("__hash__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__repr__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__lt__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__le__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__eq__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__ne__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__gt__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__ge__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__iter__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__len__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__contains__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__sub__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__rsub__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__and__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__rand__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__xor__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__rxor__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__or__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("__ror__"))
    status = status | _container_member_add(namespace, captures, tag, cstr("copy"))
    status = status | _container_member_add(namespace, captures, tag, cstr("difference"))
    status = status | _container_member_add(namespace, captures, tag, cstr("intersection"))
    status = status | _container_member_add(namespace, captures, tag, cstr("isdisjoint"))
    status = status | _container_member_add(namespace, captures, tag, cstr("issubset"))
    status = status | _container_member_add(namespace, captures, tag, cstr("issuperset"))
    status = status | _container_member_add(namespace, captures, tag, cstr("symmetric_difference"))
    status = status | _container_member_add(namespace, captures, tag, cstr("union"))
    return status


def _container_namespace_fill(namespace, index: int, captures) -> int:
    """list's (``index`` 3), set's (4) or frozenset's (12) members. A list and
    a set are unhashable; a frozenset has no member that changes it."""
    if index == 12:
        return _frozenset_namespace_fill(namespace, captures)
    none = global_load_ptr("py_None")
    py_incref(none)
    status: int = _object_namespace_add(namespace, cstr("__hash__"), none, 0)
    if index == 3:
        tag: int = PY_TYPE_LIST
        status = status | _container_member_add(namespace, captures, tag, cstr("__init__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__repr__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__lt__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__le__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__eq__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__ne__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__gt__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__ge__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__iter__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__len__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__getitem__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__setitem__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__delitem__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__add__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__mul__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__rmul__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__contains__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__iadd__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__imul__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("__reversed__"))
        status = status | _container_member_add(namespace, captures, tag, cstr("append"))
        status = status | _container_member_add(namespace, captures, tag, cstr("clear"))
        status = status | _container_member_add(namespace, captures, tag, cstr("copy"))
        status = status | _container_member_add(namespace, captures, tag, cstr("count"))
        status = status | _container_member_add(namespace, captures, tag, cstr("extend"))
        status = status | _container_member_add(namespace, captures, tag, cstr("index"))
        status = status | _container_member_add(namespace, captures, tag, cstr("insert"))
        status = status | _container_member_add(namespace, captures, tag, cstr("pop"))
        status = status | _container_member_add(namespace, captures, tag, cstr("remove"))
        status = status | _container_member_add(namespace, captures, tag, cstr("reverse"))
        status = status | _container_member_add(namespace, captures, tag, cstr("sort"))
        return status
    tag2: int = PY_TYPE_SET
    status = status | _container_member_add(namespace, captures, tag2, cstr("__init__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__repr__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__lt__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__le__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__eq__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__ne__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__gt__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__ge__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__iter__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__len__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__contains__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__sub__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__rsub__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__and__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__rand__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__xor__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__rxor__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__or__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__ror__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__isub__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__iand__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__ixor__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("__ior__"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("add"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("clear"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("copy"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("discard"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("difference"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("difference_update"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("intersection"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("intersection_update"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("isdisjoint"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("issubset"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("issuperset"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("pop"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("remove"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("symmetric_difference"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("symmetric_difference_update"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("union"))
    status = status | _container_member_add(namespace, captures, tag2, cstr("update"))
    return status


@c_abi_export("py_class_mark_builtin_container_subclass")
def py_class_mark_builtin_container_subclass(cls) -> None:
    """``cls`` derives from the builtin list, set, frozenset, property,
    staticmethod or classmethod, which its MRO holds."""
    if ptr_is_null(cls) != 0:
        return
    # Special-method lookup reads these namespaces under the graph lock, where
    # it cannot build them: publish them before any instance exists.
    _builtin_namespace(3)
    _builtin_namespace(4)
    if _class_mro_holds(cls, global_load_ptr("pcc_type_cls_frozenset")) != 0:
        _builtin_namespace(12)
    index: int = _DESCRIPTOR_NAMESPACE
    while index <= 16:
        base = _namespace_class(index)
        if ptr_is_null(base) == 0 and _class_mro_holds(cls, base) != 0:
            _builtin_namespace(index)
        index = index + 1
    if _class_reserve_payload(cls) == 0:
        py_raise_owned(py_exc_new(3, cstr("class instance layout is already sealed")))
        return
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET,
                   PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS, "relaxed")


@c_abi_export("py_builtin_exception_member")
def py_builtin_exception_member(exc, name):
    """``exc.name`` from the builtin exception namespaces along the class of
    a builtin exception object or of an instance of a C exception type, bound,
    or NULL with no exception set."""
    if ptr_is_null(exc) != 0 or ptr_is_null(name) != 0:
        return null()
    type_obj = pcc_capi_exception_type(exc)
    if ptr_is_null(type_obj) != 0 and _member_tag(exc) != PY_TYPE_EXC:
        return null()
    if _names_contain(_builtin_namespace_names(0), name) == 0:
        return null()
    if ptr_is_null(type_obj) == 0:
        cls = pcc_capi_exception_class_below(type_obj)
    else:
        cls = pcc_gc_load_ptr(exc, ptr_add(exc, 16))
    if ptr_is_null(cls) != 0:
        return null()
    member = _builtin_mro_member(cls, name, 1)
    if ptr_is_null(member) != 0:
        return null()
    bound = py_instance_bind_method(member, exc, name)
    py_decref(member)
    return bound


@c_abi_export("pcc_class_super_mro_index")
def _super_mro_index(start_cls, from_cls) -> int:
    """Position of ``from_cls`` in ``start_cls``'s MRO, or -1."""
    n_mro: int = load_i32(start_cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(start_cls, PYCLASSOBJECT_MRO_OFFSET)
    found: int = -1
    i: int = 0
    while found < 0 and i < n_mro:
        m = pcc_gc_load_ptr(start_cls, ptr_add(mro, i * C_POINTER_SIZE))
        if ptr_eq(m, from_cls) != 0:
            found = i
        i = i + 1
    return found


def _super_start_type(receiver, from_cls):
    """CPython's super_check: the type the attribute search starts from.

    A class receiver that has ``from_cls`` in its MRO is itself the start type
    (a classmethod's ``cls``); otherwise the receiver's class is. NULL when
    neither holds; the caller raises CPython's TypeError.
    """
    if ptr_is_null(receiver) != 0 or is_tagged_int(receiver) != 0:
        return null()
    if _ptr_is_class(receiver):
        if _super_mro_index(receiver, from_cls) >= 0:
            return receiver
        # A class is an instance of its metaclass: super() in a metaclass
        # method called on a class starts from the metaclass.
        metaclass = _metaclass(receiver)
        if ptr_is_null(metaclass) == 0 and _super_mro_index(metaclass, from_cls) >= 0:
            return metaclass
        return null()
    if _ptr_is_instance(receiver):
        return pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
    return null()


@c_abi_export("pcc_class_super_c_start")
def _super_c_start(receiver, from_cls):
    """BORROW the C type a super() search starts from, or NULL when only pcc
    classes take part: the class statement had a C type among its bases, or a
    pcc class is a mixin of such a class."""
    if _ptr_is_class(from_cls) and (_ptr_is_class(receiver) or _special_native_instance(receiver)):
        return null()
    return pcc_capi_super_start(receiver, from_cls)


def _super_proxy_member(start, from_cls, receiver, name):
    """NEW metadata of the proxy itself, only after a clean MRO miss."""
    if _strs_eq(name, cstr("__thisclass__")) != 0:
        value = from_cls
    elif _strs_eq(name, cstr("__self__")) != 0:
        value = receiver
    elif _strs_eq(name, cstr("__self_class__")) != 0:
        value = start
    else:
        return _super_raise_missing(name)
    py_incref(value)
    return value


@c_abi_export("pcc_class_super_c_getattr")
def _super_c_getattr(start, from_cls, receiver, name):
    if _strs_eq(name, cstr("__class__")) != 0:
        return py_builtin_type_for_tag(-3)
    result = pcc_capi_super_getattr(start, from_cls, receiver, name)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        return _super_proxy_member(start, from_cls, receiver, name)
    return result


# PyFuncObject.entry, as py_obj_method_has_native_entry reads it.
_FUNC_ENTRY_OFFSET: int = 56

# The MRO slot's address distinguishes a search *after* the receiver's
# exact class from a lookup on that class or one of its instances. Use the
# ordinary thread-local class resolution table and its mutation epoch.
# The payload is the compiled entry, never a function object or receiver.
_ATTR_RES_SUPER_ENTRY = 10
# The member of a builtin type that a search after one class of an MRO ends
# at. The address of that class's own MRO slot stands for the search.
_ATTR_RES_SUPER_MEMBER = 14
_attr_res_find = extern("pcc_class_attr_res_find", (c_ptr, c_ptr, c_int64), c_ptr)
_attr_res_hold = extern("pcc_class_attr_res_hold", (c_ptr,), c_ptr)
_attr_res_store = extern("pcc_class_attr_res_store", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_void)
_class_attr_cache_epoch = extern("pcc_class_attr_cache_epoch", (), c_int64)


def _namespace_holds(cls, name, function) -> int:
    """Whether the namespace of ``cls`` has ``function`` itself under ``name``,
    not a descriptor that has it."""
    attrs = py_class_attrs_dict(cls, 0)
    key = pcc_cached_name_key(name)
    if ptr_is_null(attrs) != 0 or ptr_is_null(key) != 0:
        return 0
    held = py_dict_get(attrs, key)
    if ptr_is_null(held) != 0:
        return 0
    same: int = ptr_eq(held, function)
    py_decref(held)
    return same


def _super_own_function(from_cls, receiver, name, code, out_self):
    """BORROW the plain function that the first class after ``from_cls`` in the
    receiver's MRO has under ``name``, or NULL when py_super_getattr must
    answer. ``out_self`` gets ``receiver`` for a function that binds it, and
    ``code`` itself is returned when it is the method's compiled entry."""
    if load_i8(name, 0) == 95 and _strs_eq(name, cstr("__class__")) != 0:
        return null()
    if not _ptr_is_class(from_cls):
        return null()
    key = null()
    epoch: int = 0
    if _special_native_instance(receiver):
        # Both operands are native. The instance check already validated
        # the class slot, so read it with the barrier and walk its live MRO.
        start_cls = pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(code) == 0 and ptr_eq(start_cls, from_cls) != 0:
            key = ptr_add(start_cls, PYCLASSOBJECT_MRO_OFFSET)
            known = _attr_res_find(key, name, _ATTR_RES_SUPER_ENTRY)
            if ptr_is_null(known) == 0 and load_i64(known, 16) == ptr_to_int(code):
                return code
            epoch = _class_attr_cache_epoch()
    elif _ptr_is_class(receiver):
        start_cls = _super_start_type(receiver, from_cls)
        if ptr_is_null(start_cls) != 0:
            return null()
    else:
        # Mixed C types, unbound proxies and errors belong to _super_lookup.
        return null()
    start: int = _super_mro_index(start_cls, from_cls)
    if start < 0:
        return null()
    n_mro: int = load_i32(start_cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(start_cls, PYCLASSOBJECT_MRO_OFFSET)
    method = null()
    owner = null()
    j: int = start + 1
    while ptr_is_null(method) != 0 and j < n_mro:
        m = pcc_gc_load_ptr(start_cls, ptr_add(mro, j * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            owner = m
            method = _own_method(m, name)
            # type.__new__ gives the method table only the plain functions of
            # its namespace.
            if ptr_is_null(method) != 0 and _class_own_member(m, name) != 0:
                return null()
            if ptr_is_null(method) != 0 and (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                # A class after a builtin type does not hide what that has.
                names = _builtin_base_names(m)
                if ptr_is_null(names) == 0 and _names_contain(names, name) != 0:
                    return null()
        j = j + 1
    if ptr_is_null(method) != 0 or ptr_eq(method, code) != 0:
        # A compiled staticmethod's or classmethod's table entry is its body.
        return method
    if not _ptr_can_have_header(method) or load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    if ptr_eq(receiver, start_cls) != 0 or _function_binds_instance(method) == 0:
        return null()
    if _namespace_holds(owner, name, method) == 0:
        # The function of a staticmethod or classmethod that has captures.
        return null()
    if ptr_is_null(code) == 0 and ptr_eq(load_ptr(method, _FUNC_ENTRY_OFFSET), code) != 0:
        if ptr_is_null(key) == 0:
            _attr_res_store(key, name, _ATTR_RES_SUPER_ENTRY, ptr_to_int(code), epoch)
        return code
    store_ptr(out_self, 0, receiver)
    return method


def _super_place(start_cls, start: int):
    """Slot ``start`` of the MRO of ``start_cls``."""
    return ptr_add(load_ptr(start_cls, PYCLASSOBJECT_MRO_OFFSET), start * C_POINTER_SIZE)


def _super_known_member(from_cls, receiver, name):
    """NEW member of a builtin type that _super_lookup recorded for this
    search, or NULL. It binds ``receiver``, an instance."""
    if not _ptr_is_class(from_cls) or not _special_native_instance(receiver):
        return null()
    start_cls = pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
    start: int = _super_mro_index(start_cls, from_cls)
    if start < 0:
        return null()
    known = _attr_res_find(_super_place(start_cls, start), name, _ATTR_RES_SUPER_MEMBER)
    if ptr_is_null(known) != 0:
        return null()
    return _attr_res_hold(known)


@c_abi_export("py_super_method")
def py_super_method(from_cls, receiver, name, code, out_self):
    """``super(from_cls, receiver).name`` for a call.

    ``code`` is the compiled entry of the method that the declared parent has,
    or NULL. The result is NULL without an exception when the search ends at
    that method, and the caller calls its body directly. Any other class that
    the receiver's MRO has in between can give a method of another kind or
    signature, or any other object: the result is then a NEW reference to what
    to call, and ``*out_self`` a NEW reference to the receiver that goes before
    the arguments, or NULL when the attribute is already bound.
    """
    store_ptr(out_self, 0, null())
    if ptr_is_null(name) == 0:
        if ptr_is_null(code) != 0:
            member = _super_known_member(from_cls, receiver, name)
            if ptr_is_null(member) == 0:
                py_incref(receiver)
                store_ptr(out_self, 0, receiver)
                return member
        function = _super_own_function(from_cls, receiver, name, code, out_self)
        if ptr_is_null(function) == 0:
            if ptr_eq(function, code) != 0:
                return null()
            py_incref(receiver)
            py_incref(function)
            return function
    return _super_lookup(null(), from_cls, receiver, name, out_self)


@c_abi_export("py_super_getattr")
def py_super_getattr(start_cls, from_cls, receiver, name):
    """The bound attribute as a value, including its receiver when applicable."""
    return _super_lookup(start_cls, from_cls, receiver, name, null())


def _keeps_builtin_value(cls) -> int:
    """Whether ``cls`` is str, bytes, bytearray, tuple, int, float or complex itself:
    an instance of a subclass keeps a value of the type."""
    tag: int = py_builtin_type_class_tag(cls)
    return 1 if (tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY
                 or tag == PY_TYPE_TUPLE or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX) else 0


def _super_lookup(start_cls, from_cls, receiver, name, out_self):
    """``super(from_cls, receiver).name`` with CPython's descriptor binding.

    The search starts after ``from_cls`` in ``start_cls``'s MRO and reads each
    class's own namespace, so it needs no compile-time knowledge of the bases.
    A function binds to an instance receiver; for a receiver that is the start
    type itself (a classmethod's ``cls``) it stays a plain function; other
    descriptors (classmethod, staticmethod, property, ``__get__``) bind with
    the start type as owner. Returns a NEW reference. An immediate call may
    also receive a NEW self in out_self instead of a bound wrapper.
    """
    epoch: int = _class_attr_cache_epoch()
    if ptr_is_null(name) == 0:
        c_start = _super_c_start(receiver, from_cls)
        if ptr_is_null(c_start) == 0:
            return _super_c_getattr(c_start, from_cls, receiver, name)
    if not _ptr_is_class(from_cls):
        return _super_raise_not_type(from_cls)
    if ptr_is_null(name) != 0:
        py_raise_owned(py_exc_new(3, cstr("super(): attribute name is NULL")))
        return null()
    unbound: int = ptr_eq(receiver, global_load_ptr("py_None"))
    start: int = -1
    if unbound == 0:
        if ptr_is_null(start_cls) != 0:
            start_cls = _super_start_type(receiver, from_cls)
        if ptr_is_null(start_cls) == 0 and _ptr_is_class(start_cls):
            start = _super_mro_index(start_cls, from_cls)
        if start < 0:
            return _super_raise_not_subtype(receiver, start_cls, from_cls)
    # Only __class__ bypasses the search, and even it requires a valid super.
    if _strs_eq(name, cstr("__class__")) != 0:
        return py_builtin_type_for_tag(-3)
    if unbound != 0:
        return _super_proxy_member(receiver, from_cls, receiver, name)
    if _strs_eq(name, cstr("__new__")) != 0:
        _super_new_prepare(start_cls)
        if py_err_occurred() != 0:
            return null()
    owned_key: int = 0
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return null()
        owned_key = 1
    n_mro: int = load_i32(start_cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(start_cls, PYCLASSOBJECT_MRO_OFFSET)
    found = null()
    blocked = null()
    blocked_name = null()
    takes_receiver: int = 0
    root = global_load_ptr("py_object_root_cache")
    j: int = start + 1
    while ptr_is_null(found) != 0 and ptr_is_null(blocked) != 0 and j < n_mro:
        m = pcc_gc_load_ptr(start_cls, ptr_add(mro, j * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            attrs = py_class_attrs_dict(m, 0)
            if ptr_is_null(attrs) == 0:
                found = py_dict_get(attrs, key)
                if ptr_is_null(found) == 0 and _keeps_builtin_value(m) != 0:
                    takes_receiver = 1
            if ptr_is_null(found) != 0 and py_err_occurred() == 0:
                # Builtin bases answer from CPython's namespace.
                table = _builtin_base_names(m)
                if ptr_is_null(table) == 0 and _names_contain(table, name) != 0:
                    namespace_index: int = _builtin_namespace_index(m)
                    if namespace_index >= 0:
                        found = _builtin_namespace_get(namespace_index, name)
                        # A method in any earlier class takes precedence.
                        if (ptr_is_null(found) == 0 and
                                (namespace_index == 2 or namespace_index == 3
                                 or namespace_index == 4 or namespace_index == 12
                                 or _exception_namespace_tag(namespace_index) >= 0)):
                            takes_receiver = 1
                    if ptr_is_null(found) != 0 and py_err_occurred() == 0:
                        blocked = m
                        blocked_name = _super_class_name(m)
                elif ptr_eq(m, root) != 0:
                    found = _object_namespace_get(name)
                elif py_builtin_type_class_tag(m) == PY_TYPE_CLASS:
                    # A metaclass's super() reaches builtin type.
                    found = _type_namespace_get(name)
        j = j + 1
    if owned_key != 0:
        py_decref(key)
    if ptr_is_null(found) != 0:
        if py_err_occurred() != 0:
            return null()
        if ptr_is_null(blocked) == 0:
            return _super_raise_builtin_gap(blocked_name, name)
        return _super_proxy_member(start_cls, from_cls, receiver, name)
    instance = receiver
    if ptr_eq(receiver, start_cls) != 0:
        instance = null()
    if is_tagged_int(found) == 0 and load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        if ptr_is_null(instance) != 0 or _function_binds_instance(found) == 0:
            return found
        if takes_receiver != 0 and ptr_is_null(out_self) == 0:
            # The members of dict, list, set, frozenset, str, tuple, the
            # numbers and the exceptions take the receiver before the
            # arguments, and check both.
            # Other builtins may require a bound signature.
            if _special_native_instance(instance):
                _attr_res_store(
                    _super_place(start_cls, start), name, _ATTR_RES_SUPER_MEMBER, ptr_to_int(found), epoch)
            py_incref(instance)
            store_ptr(out_self, 0, instance)
            return found
        bound = py_instance_bind_method(found, instance, name)
        py_decref(found)
        return bound
    obj = instance
    if ptr_is_null(obj) != 0:
        obj = global_load_ptr("py_None")
    bound = _descriptor_call_get(found, obj, start_cls)
    if ptr_is_null(bound) == 0:
        py_decref(found)
        return bound
    if py_err_occurred() != 0:
        py_decref(found)
        return null()
    return found


_SUPER_THIS_CLASS = 0
_SUPER_SELF = 1
_SUPER_SELF_CLASS = 2
_SUPER_OPERAND_COUNT = 3
_SUPER_RESULT = 3
define_global_i32("pcc_super_proxy_borrowed", -1)
define_global_i32("pcc_super_proxy_owned", 4)


@c_abi_export("pcc_class_super_proxy_getattr")
def _super_proxy_getattr(receiver, text):
    # Read the stored operands without dispatch. A descriptor in the MRO
    # can shadow the public names without changing these operands.
    if _strs_eq(text, cstr("__class__")) != 0:
        return py_obj_getattr_default(receiver, text)
    # Ordinary field reads may dispatch __getattribute__ when descriptors
    # become active. Looking up __self_class__ this way re-enters this hook.
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    pcc_gc_frame_enter(global_addr("pcc_super_proxy_borrowed"), borrowed)
    operands = stack_alloc(4 * C_POINTER_SIZE)
    memset(operands, 0, 4 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_super_proxy_owned"), operands)
    index: int = 0
    while index < _SUPER_OPERAND_COUNT:
        target = ptr_add(operands, index * C_POINTER_SIZE)
        if py_instance_load_stored_field(load_ptr(borrowed, 0), index, target) != 0:
            break
        if ptr_is_null(load_ptr(target, 0)) != 0:
            _super_raise_missing(text)
            break
        index = index + 1
    result = ptr_add(operands, _SUPER_RESULT * C_POINTER_SIZE)
    if index == _SUPER_OPERAND_COUNT and py_err_occurred() == 0:
        store_ptr(result, 0, py_super_getattr(
            load_ptr(operands, _SUPER_SELF_CLASS * C_POINTER_SIZE),
            load_ptr(operands, _SUPER_THIS_CLASS * C_POINTER_SIZE),
            load_ptr(operands, _SUPER_SELF * C_POINTER_SIZE), text,
        ))
    while index > 0:
        index = index - 1
        pcc_gc_store_root(ptr_add(operands, index * C_POINTER_SIZE), null())
    pcc_gc_frame_leave(operands)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


def _super_object_getattribute_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    receiver = py_tuple_get(args, 0)
    name = py_tuple_get(args, 1)
    text = py_str_utf8(name)
    if ptr_eq(_object_receiver_class(receiver), global_load_ptr("pcc_type_cls_super")) != 0:
        result = _super_proxy_getattr(receiver, text)
    elif _strs_eq(text, cstr("__class__")) != 0:
        result = py_obj_getattr_default(receiver, text)
    else:
        start = py_obj_getattr_default(receiver, cstr("__self_class__"))
        this = py_obj_getattr_default(receiver, cstr("__thisclass__"))
        obj = py_obj_getattr_default(receiver, cstr("__self__"))
        result = py_super_getattr(start, this, obj, text)
        py_decref(start)
        py_decref(this)
        py_decref(obj)
    py_decref(name)
    py_decref(receiver)
    return result


@c_abi_export("pcc_class_bind_member")
def pcc_class_bind_member(cls, obj, name):
    """NEW member ``name`` of ``cls`` bound to ``obj``, a runtime object whose
    class it is; NULL when no class of the MRO has it."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return null()
    found = null()
    index: int = 0
    while index < n_mro and ptr_is_null(found) != 0:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            attrs = py_class_attrs_dict(owner, 0)
            if ptr_is_null(attrs) == 0:
                found = py_dict_get(attrs, key)
        index = index + 1
    py_decref(key)
    if ptr_is_null(found) != 0:
        return null()
    if is_tagged_int(found) == 0 and load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        if _function_binds_instance(found) == 0:
            return found
        bound = py_instance_bind_method(found, obj, name)
        py_decref(found)
        return bound
    bound = _descriptor_call_get(found, obj, cls)
    if ptr_is_null(bound) == 0 or py_err_occurred() != 0:
        py_decref(found)
        return bound
    return found


def _super_object_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # A call of the class through a variable: super.__new__(cls, type, obj).
    count: int = py_tuple_len(args)
    if count == 1:
        py_raise_owned(py_exc_new(7, cstr("super(): no arguments")))
        return null()
    if count > 3:
        py_raise_owned(py_exc_new(3, cstr("super() takes at most 2 arguments")))
        return null()
    from_cls = py_tuple_get(args, 1)
    result = null()
    if count == 3:
        receiver = py_tuple_get(args, 2)
        result = py_super_new(from_cls, receiver)
        py_decref(receiver)
    else:
        result = py_super_new(from_cls, global_load_ptr("py_None"))
    py_decref(from_cls)
    return result


@c_abi_export("py_super_type_init")
def py_super_type_init(cls) -> None:
    """Give the new ``super`` class its attribute lookup and its constructor,
    before anyone sees it."""
    maker = py_func_new_bound(_super_object_new_entry, null(), cstr("__new__"), null())
    if ptr_is_null(maker) == 0:
        py_class_setattr_raw(cls, cstr("__new__"), maker)
        py_class_add_method(cls, cstr("__new__"), maker)
        py_decref(maker)
    entry = py_func_new_bound(
        _super_object_getattribute_entry, null(), cstr("__getattribute__"), null(),
    )
    if ptr_is_null(entry) == 0:
        # The method table borrows the function that the namespace owns.
        py_class_setattr_raw(cls, cstr("__getattribute__"), entry)
        py_class_add_method(cls, cstr("__getattribute__"), entry)
        py_decref(entry)


@c_abi_export("py_super_new")
def py_super_new(from_cls, receiver):
    """``super(from_cls, receiver)`` kept as a value, a NEW reference.

    An attribute read straight from the call needs no object: that is
    py_super_getattr.
    """
    start = _super_c_start(receiver, from_cls)
    if ptr_is_null(start) != 0:
        if not _ptr_is_class(from_cls):
            return _super_raise_not_type(from_cls)
        if ptr_eq(receiver, global_load_ptr("py_None")) != 0:
            # super(T) and super(T, None) are the same unbound proxy.
            start = receiver
        else:
            start = _super_start_type(receiver, from_cls)
            if ptr_is_null(start) != 0 or _super_mro_index(start, from_cls) < 0:
                return _super_raise_not_subtype(receiver, start, from_cls)
    cls = py_builtin_type_for_tag(-3)
    if ptr_is_null(cls) != 0:
        return null()
    made = py_instance_new(cls)
    py_decref(cls)
    if ptr_is_null(made) == 0:
        py_instance_set_field(made, _SUPER_THIS_CLASS, from_cls)
        py_instance_set_field(made, _SUPER_SELF, receiver)
        py_instance_set_field(made, _SUPER_SELF_CLASS, start)
    return made


define_global_i32("pcc_class_definition_abort_error_map", 1)


@c_abi_export("py_class_abort_definition_slots")
def py_class_abort_definition_slots(class_slot: c_ptr) -> None:
    # Keep exception ownership in the semantic layer. The freestanding entry
    # owns only graph detach and deferred disposal; class_slot is the caller's
    # still-registered root, never a borrowed managed address.
    error = stack_alloc(C_POINTER_SIZE)
    store_ptr(error, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_class_definition_abort_error_map"), error)
    py_tls_exc_swap_slot(error)
    pcc_class_abort_definition_slots(class_slot)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(error)


def _class_retain_live(cls) -> int:
    """Take a reference to a listed class unless its last one is gone. The
    caller holds the graph lock, so the class is still in memory."""
    flags: int = atomic_load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET, "acquire")
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return 1
    if (flags & PY_FLAG_GC_DEALLOCATING) != 0:
        return 0
    while True:
        references: int = atomic_load_i64(cls, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed")
        if references <= 0:
            return 0
        if atomic_cas_i64(cls, PYOBJECTHEADER_REFCOUNT_OFFSET, references, references + 1,
                          "relaxed", "relaxed") == references:
            return 1


def _class_has_direct_base(cls, base) -> int:
    """Whether ``base`` is in ``cls.__bases__``."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_BASES_OFFSET)
    bases = load_ptr(cls, PYCLASSOBJECT_BASES_OFFSET)
    if count <= 0 or ptr_is_null(bases) != 0:
        return 1 if ptr_eq(base, global_load_ptr("py_object_root_cache")) != 0 and ptr_eq(cls, base) == 0 else 0
    index: int = 0
    while index < count:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(bases, index * C_POINTER_SIZE)), base) != 0:
            return 1
        index = index + 1
    return 0


def _exception_class_index(cls) -> int:
    """The index of a builtin exception class in py_exc_classes, else -1."""
    index: int = 0
    while index < 65:
        if ptr_eq(load_ptr(global_addr("py_exc_classes"), index * C_POINTER_SIZE), cls) != 0:
            return index
        index = index + 1
    return -1


def _append_exception_subclasses(result, cls) -> int:
    """Append the builtin exception classes based on ``cls``. The runtime makes
    each when it is first used; CPython lists its static ones by name."""
    last = null()
    while True:
        found = null()
        index: int = 0
        while index < 65:
            candidate = py_exc_builtin_class(index)
            if ptr_is_null(candidate) != 0:
                return -1
            name = load_ptr(candidate, PYCLASSOBJECT_NAME_OFFSET)
            if (_class_has_direct_base(candidate, cls) != 0
                    and (ptr_is_null(last) != 0 or strcmp(name, last) > 0)
                    and (ptr_is_null(found) != 0
                         or strcmp(name, load_ptr(found, PYCLASSOBJECT_NAME_OFFSET)) < 0)):
                found = candidate
            index = index + 1
        if ptr_is_null(found) != 0:
            return 0
        py_list_append(result, found)
        if py_err_occurred() != 0:
            return -1
        last = load_ptr(found, PYCLASSOBJECT_NAME_OFFSET)


@c_abi_export("pcc_class_subclasses")
def _class_subclasses(cls):
    """NEW list: the live classes whose bases include ``cls``, oldest first.
    For NULL every live class."""
    result = py_list_new(0)
    if ptr_is_null(result) != 0:
        return null()
    is_exception: int = 1 if ptr_is_null(cls) == 0 and _exception_class_index(cls) >= 0 else 0
    if is_exception != 0 and _append_exception_subclasses(result, cls) != 0:
        py_decref(result)
        return null()
    if ptr_is_null(cls) == 0 and ptr_eq(cls, global_load_ptr("pcc_type_cls_int")) != 0:
        # bool is made when it is first used, too.
        py_decref(py_builtin_type_for_tag(PY_TYPE_BOOL))
    pcc_py_gc_minor_graph_lock()
    classes = global_load_ptr("pcc_class_list")
    count: int = load_i64(global_addr("pcc_class_list_count"), 0)
    held = malloc((count + 1) * C_POINTER_SIZE)
    n_held: int = 0
    index: int = 0
    while index < count and ptr_is_null(held) == 0:
        candidate = load_ptr(classes, index * C_POINTER_SIZE)
        if ((ptr_is_null(cls) != 0 or _class_has_direct_base(candidate, cls) != 0)
                and (is_exception == 0 or _exception_class_index(candidate) < 0)
                and _class_retain_live(candidate) != 0):
            store_ptr(held, n_held * C_POINTER_SIZE, candidate)
            n_held = n_held + 1
        index = index + 1
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(held) != 0:
        py_raise_owned(py_exc_new(19, cstr("subclass list allocation failed")))
    index = 0
    while index < n_held:
        candidate = load_ptr(held, index * C_POINTER_SIZE)
        if py_err_occurred() == 0:
            py_list_append(result, candidate)
        py_decref(candidate)
        index = index + 1
    free(held)
    if py_err_occurred() != 0:
        py_decref(result)
        return null()
    return result


def _dir_object_result(receiver_slot):
    # Explicit object.__dir__(x) bypasses x's override. Only dir(x) sorts.
    slots = stack_alloc(_DIR_FRAME_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_DIR_FRAME_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_DIR_FRAME_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    suspended: int = 0
    result = null()
    if count == _DIR_FRAME_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        if (_special_copy(slots, tokens, _DIR_SOURCE, receiver_slot, 0) == 0
                and _dir_default_names(slots, tokens) == 0):
            result = _object_new_ref(load_ptr(slots, _DIR_NAMES * C_POINTER_SIZE))
    else:
        _special_error(cstr("object.__dir__ root registration failed"))
    _special_close(slots, tokens, handles, count, suspended)
    return result
