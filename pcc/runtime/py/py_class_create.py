"""Making and freeing classes: bases, MRO, layout, __init_subclass__ and abc.

Split off py_class.py; see py_class_members.py for the shared helpers.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void, c_bool
from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_WEAKREF,
    PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_FLAG_CLASS_SLOTS_ONLY,
    PY_TYPE_NONE,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_NOTIMPLEMENTED,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    C_POINTER_SIZE,
    PYCLASSMETHOD_FUNC_OFFSET,
    PYCLASSMETHOD_SIZE,
    PYCLASSMETHODOBJECT_FUNC_OFFSET,
    PYCLASSOBJECT_ATTRS_OFFSET,
    PYCLASSOBJECT_BASES_OFFSET,
    PYCLASSOBJECT_FIELD_NAMES_OFFSET,
    PYCLASSOBJECT_INSTANCE_SIZE_OFFSET,
    PYCLASSOBJECT_METACLASS_OFFSET,
    PYCLASSOBJECT_METHODS_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYCLASSOBJECT_N_BASES_OFFSET,
    PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYCLASSOBJECT_SIZE,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
    PYINSTANCEOBJECT_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_FUNC_NATIVE_MEMBER,
    PY_FLAG_IMMORTAL,
    PYPROPERTYOBJECT_DOC_OFFSET,
    PYPROPERTYOBJECT_FDEL_OFFSET,
    PYPROPERTYOBJECT_FGET_OFFSET,
    PYPROPERTYOBJECT_FSET_OFFSET,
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
    PY_TYPE_CEXT_TAG_BASE,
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
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i32,
    atomic_load_i32,
    cstr,
    define_global_i32,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    int_to_ptr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memmove,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    realloc,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_obj_load_method_at = extern("py_obj_load_method_at", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_attribute_error_if_unset = extern("py_attribute_error_if_unset", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_for_call = extern("py_obj_getattr_for_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_call_kwargs = extern("py_func_call_kwargs", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_snapshot_method_captures = extern("py_func_snapshot_method_captures", (c_ptr,), c_ptr)
py_func_call_kwargs_snapshot = extern("py_func_call_kwargs_snapshot", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_func_try_vector_call_method = extern(
    "py_func_try_vector_call_method", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_func_try_vector_call_snapshot = extern(
    "py_func_try_vector_call_snapshot", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_frame_top = extern("py_frame_top", (), c_ptr)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)
pcc_dict_get_name_bytes = extern("pcc_dict_get_name_bytes", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_storage_slots = extern("py_dict_storage_slots", (c_ptr, c_ptr), c_int64)
py_dict_get_default_slots = extern("py_dict_get_default_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_tuple_from_splat = extern("py_tuple_from_splat", (c_ptr,), c_ptr)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int32)
py_subs_alloc_user_tag = extern("py_subs_alloc_user_tag", (), c_int32)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_capi_type_from_namespace = extern("pcc_capi_type_from_namespace", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_from_objects = extern("pcc_capi_type_from_objects", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_setitem = extern("py_list_setitem", (c_ptr, c_int64, c_ptr), c_int64)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
pcc_gc_free_dead_instance = extern("pcc_gc_free_dead_instance", (c_ptr,), c_int64)
pcc_gc_note_object_freeing = extern(
    "pcc_gc_note_object_freeing", (c_ptr,), c_void
)
py_user_del_dispatch = extern("py_user_del_dispatch", (c_ptr,), c_void)
py_weakref_disown = extern("py_weakref_disown", (c_ptr,), c_void)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
py_weakref_is_proxy_class = extern("py_weakref_is_proxy_class", (c_ptr,), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)

# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_exc_layout_count = extern("py_exc_layout_count", (c_ptr,), c_int64)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_publish_initialized = extern(
    "pcc_gc_publish_initialized", (c_ptr,), c_void
)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_cached_name_key = extern("pcc_cached_name_key", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr),
    c_ptr,
)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_cleanup_one_root_preserving_exception = extern(
    "py_cleanup_one_root_preserving_exception", (c_ptr,), c_void,
)
pcc_class_retire_metaclass = extern("pcc_class_retire_metaclass", (c_ptr,), c_void)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)

# ---- abc: abstract base classes -------------------------------------------
# The class flags and the ABC class global are defined with the module's
# other globals at the top of this file.
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_frozenset_new = extern("py_frozenset_new", (), c_ptr)
py_set_freeze_unpublished = extern("py_set_freeze_unpublished", (c_ptr,), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_abc_metaclass_fill = extern("py_abc_metaclass_fill", (c_ptr,), c_int64)
py_abc_class_created = extern("py_abc_class_created", (c_ptr,), c_int64)
py_func_try_vector_call_named_roots = extern(
    "py_func_try_vector_call_named_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_ptr
)
py_class_call_borrowed_roots = extern("py_class_call_borrowed_roots", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_container_method_call_roots = extern("pcc_container_method_call_roots", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_inherited_init_call = extern(
    "pcc_inherited_init_call", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_inherited_member_call_roots = extern(
    "pcc_inherited_member_call_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_number_new_roots = extern("pcc_number_new_roots", (c_ptr, c_ptr, c_ptr), c_int64)
py_instance_call_borrowed_roots = extern(
    "py_instance_call_borrowed_roots", (c_ptr, c_ptr, c_int64, c_ptr), c_int64
)
py_func_try_vector_call_keywords = extern(
    "py_func_try_vector_call_keywords", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_func_try_vector_call_method_roots = extern(
    "py_func_try_vector_call_method_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_ptr
)
py_tuple_from_owned_roots = extern(
    "py_tuple_from_owned_roots", (c_ptr, c_int64, c_ptr), c_int64
)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_register_continuation_root_node = extern(
    "pcc_gc_register_continuation_root_node", (c_ptr, c_ptr), c_ptr
)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
py_set_new = extern("py_set_new", (), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)

# Helpers of the other py_class modules.
_class_require_result = extern("pcc_class_require_result", (c_ptr, c_ptr, c_ptr), c_ptr)
_object_root = extern("pcc_class_object_root", (), c_ptr)
py_str_isidentifier = extern("py_str_isidentifier", (c_ptr,), c_int64)
py_class_number_base = extern("py_class_number_base", (c_ptr,), c_int64)
py_class_is_bytes_subclass = extern("py_class_is_bytes_subclass", (c_ptr,), c_int64)
py_class_is_tuple_subclass = extern("py_class_is_tuple_subclass", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
_ptr_can_have_header = extern("pcc_class_ptr_can_have_header", (c_ptr,), c_bool)
_ptr_is_class_of_validated_instance = extern("pcc_class_ptr_is_class_of_validated_instance", (c_ptr,), c_bool)
_ptr_is_class = extern("pcc_class_ptr_is_class", (c_ptr,), c_bool)
_ptr_is_instance = extern("pcc_class_ptr_is_instance", (c_ptr,), c_bool)
_strs_eq = extern("pcc_class_strs_eq", (c_ptr, c_ptr), c_int64)
_method_name_signature = extern("pcc_class_method_name_signature", (c_ptr, c_ptr), c_void)
_class_lookup_in_mro = extern("pcc_class_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
_lookup_field_index = extern("pcc_class_lookup_field_index", (c_ptr, c_ptr), c_ptr)
_bump_class_attr_cache_epoch = extern("pcc_class_bump_class_attr_cache_epoch", (), c_void)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
_function_binds_instance = extern("pcc_class_function_binds_instance", (c_ptr,), c_int64)
py_func_kind = extern("py_func_kind", (c_ptr,), c_int64)
_attr_res_find = extern("pcc_class_attr_res_find", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_class_has_native_entry_alone = extern("pcc_class_has_native_entry_alone", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_class_attr_load_at = extern("pcc_class_attr_load_at", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
_no_getattribute_known = extern("pcc_class_no_getattribute_known", (c_ptr,), c_int64)
_attr_res_hold = extern("pcc_class_attr_res_hold", (c_ptr,), c_ptr)
_str_member_call_direct = extern("pcc_str_member_call_direct", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_ptr)
_class_attr_exchange = extern("pcc_class_attr_exchange", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64), c_int64)
_class_attr_drop_displaced = extern("pcc_class_attr_drop_displaced", (c_ptr,), c_void)
_class_is_structseq = extern("pcc_class_is_structseq", (c_ptr,), c_bool)
_instance_reserved_owner_slot = extern("pcc_class_instance_reserved_owner_slot", (c_ptr, c_ptr), c_ptr)
_class_reserve_payload = extern("pcc_class_reserve_payload", (c_ptr,), c_int64)
_class_has_exception_base = extern("pcc_class_has_exception_base", (c_ptr,), c_int64)
_instance_builtin_payload_slot = extern("pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
_dynamic_attr_slot = extern("pcc_class_dynamic_attr_slot", (c_ptr,), c_ptr)
_class_attr_lookup_in_mro = extern("pcc_class_attr_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
_is_extension_value = extern("pcc_class_is_extension_value", (c_ptr,), c_bool)
_descriptor_is_data = extern("pcc_class_descriptor_is_data", (c_ptr,), c_bool)
_metaclass = extern("pcc_class_metaclass", (c_ptr,), c_ptr)
_object_allocator_supports_class = extern("pcc_class_object_allocator_supports_class", (c_ptr,), c_bool)
py_class_getattr = extern("py_class_getattr", (c_ptr, c_ptr), c_ptr)
py_classmethod_new = extern("py_classmethod_new", (c_ptr,), c_ptr)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
_class_method_alias_index = extern("pcc_class_method_alias_index", (c_ptr, c_ptr), c_int64)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_class_set_metaclass = extern("py_class_set_metaclass", (c_ptr, c_ptr), c_void)
py_class_metaclass = extern("py_class_metaclass", (c_ptr,), c_ptr)
py_inherited_generic_alias = extern("py_inherited_generic_alias", (c_ptr, c_ptr, c_ptr), c_ptr)
_type_new_message_append = extern("pcc_class_type_new_message_append", (c_ptr, c_int64, c_ptr), c_int64)
py_class_resolve_bases = extern("py_class_resolve_bases", (c_ptr,), c_ptr)
_value_is_class = extern("pcc_class_value_is_class", (c_ptr,), c_int64)
_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
_class_apply_adopt = extern("pcc_class_apply_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_class_apply_namespace_bound = extern("pcc_class_apply_namespace_bound", (c_ptr, c_ptr, c_int64), c_int64)
_super_append = extern("pcc_class_super_append", (c_ptr, c_int64, c_ptr), c_int64)
_super_raise_message = extern("pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
_super_class_name = extern("pcc_class_super_class_name", (c_ptr,), c_ptr)
_names_contain = extern("pcc_class_names_contain", (c_ptr, c_ptr), c_int64)
_builtin_namespace_names = extern("pcc_class_builtin_namespace_names", (c_int64,), c_ptr)
_builtin_namespace_index = extern("pcc_class_builtin_namespace_index", (c_ptr,), c_int64)
_exception_add_note_entry = extern("pcc_class_exception_add_note_entry", (c_ptr, c_ptr), c_ptr)
_builtin_namespace = extern("pcc_class_builtin_namespace", (c_int64,), c_ptr)
py_class_mark_builtin_container_subclass = extern("py_class_mark_builtin_container_subclass", (c_ptr,), c_void)
py_super_getattr = extern("py_super_getattr", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_class_abort_definition_slots = extern("py_class_abort_definition_slots", (c_ptr,), c_void)
_special_error = extern("pcc_class_special_error", (c_ptr,), c_int64)
_special_copy = extern("pcc_class_special_copy", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
_special_adopt = extern("pcc_class_special_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_special_drop = extern("pcc_class_special_drop", (c_ptr, c_ptr, c_int64), c_void)
_special_close = extern("pcc_class_special_close", (c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_void)
_special_publish = extern("pcc_class_special_publish", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_class_write_namespace_slots = extern("py_class_write_namespace_slots", (c_ptr, c_ptr, c_ptr, c_int64), c_int64)

# As in the other py_class modules (tests/python/test_py_class_modules.py).
_ABSTRACT_CLASS_FLAG = 268435456
# frozenset's py_builtin_type_class_tag: a set object, it has no tag of its own.
_FROZENSET_CLASS_TAG = -6
_STORES_MAY_HOOK = 1
_HAS_SUBCLASS = 2
_FIELD_MAY_BE_DESCRIPTOR = 4
_HAS_DATA_DESCRIPTOR = 8
_FIELDS_OPEN = 1024
_BASES_OPEN = 4096
_ATTR_RES_METHOD = 2
_ATTR_RES_DATA_DESCRIPTOR = 5
# abc: an ABCMeta-managed class (``metaclass=ABCMeta``, or any class deriving
# from a managed one such as abc.ABC) computes ``__abstractmethods__`` when
# its class statement creates it (py_class_init_abc). A class whose set is
# non-empty is abstract and object.__new__ (py_instance_new) refuses it. Bits
# 26 and 28 are function and exception roles elsewhere and free on classes.
# Defined before every use, so each use reads a typed integer.
_ABC_MANAGED_CLASS_FLAG = 67108864
# A function's attribute dict, where py_obj_setattr keeps
# ``__isabstractmethod__``.
_FUNC_ATTRS_OFFSET = 88


def _alloc_user_tag() -> int:
    # The substrate owns the shared counter, reserved tags and exhaustion.
    return py_subs_alloc_user_tag()


def _dealloc_ptr_is_instance(o) -> bool:
    # ``_ptr_is_instance`` for an object whose header this thread is about to
    # free: provenance is already established (we hold the last reference),
    # so the radix-walk ``_ptr_can_have_header`` probe is skipped.
    o = o
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    # A valuebox is an instance of its class too, with the same layout.
    if tag != PY_TYPE_INSTANCE and tag != PY_TYPE_VALUEBOX:
        if tag < PY_TYPE_USER_CLASS_START:
            return False
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return False
    return _ptr_is_class_of_validated_instance(cls)


def _class_payload_bases(cls) -> int:
    """How many of str, tuple, int, float, complex, bytes, bytearray, dict, list, set, frozenset,
    property, staticmethod, classmethod and ReferenceType ``cls``'s MRO holds:
    each keeps its value or its items in the one appended payload owner, so
    two conflict."""
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    count: int = 0
    index: int = 0
    while index < n_mro:
        tag: int = py_builtin_type_class_tag(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)))
        if (tag == PY_TYPE_STR or tag == PY_TYPE_TUPLE or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
                or tag == PY_TYPE_COMPLEX
                or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_DICT
                or tag == PY_TYPE_LIST or tag == PY_TYPE_SET
                or tag == PY_TYPE_PROPERTY or tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD
                or tag == _FROZENSET_CLASS_TAG or tag == PY_TYPE_WEAKREF):
            count = count + 1
        index = index + 1
    return count


def _class_list_add(cls) -> int:
    """Enter a finished class in the class list; -1 without memory."""
    pcc_py_gc_minor_graph_lock()
    classes = global_load_ptr("pcc_class_list")
    count: int = load_i64(global_addr("pcc_class_list_count"), 0)
    capacity: int = load_i64(global_addr("pcc_class_list_capacity"), 0)
    if count == capacity:
        capacity = 128 if capacity == 0 else capacity + capacity
        classes = realloc(classes, capacity * C_POINTER_SIZE)
        if ptr_is_null(classes) != 0:
            pcc_py_gc_minor_graph_unlock()
            return -1
        global_store_ptr("pcc_class_list", classes)
        store_i64(global_addr("pcc_class_list_capacity"), 0, capacity)
    store_ptr(classes, count * C_POINTER_SIZE, cls)
    store_i64(global_addr("pcc_class_list_count"), 0, count + 1)
    pcc_py_gc_minor_graph_unlock()
    return 0


def _class_list_remove(cls) -> None:
    """Take a dying class out of the class list, if it was finished. The
    search starts at the youngest: classes that die are mostly young."""
    pcc_py_gc_minor_graph_lock()
    classes = global_load_ptr("pcc_class_list")
    count: int = load_i64(global_addr("pcc_class_list_count"), 0)
    place: int = count - 1
    while place >= 0 and ptr_eq(load_ptr(classes, place * C_POINTER_SIZE), cls) == 0:
        place = place - 1
    if place >= 0:
        memmove(ptr_add(classes, place * C_POINTER_SIZE), ptr_add(classes, (place + 1) * C_POINTER_SIZE),
                (count - place - 1) * C_POINTER_SIZE)
        store_i64(global_addr("pcc_class_list_count"), 0, count - 1)
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("pcc_class_enter_list_last")
def _class_enter_list_last(cls) -> int:
    pcc_py_gc_minor_graph_lock()
    _class_list_remove(cls)
    status: int = _class_list_add(cls)
    pcc_py_gc_minor_graph_unlock()
    return status


@c_abi_export("py_class_dealloc")
def py_class_dealloc(o) -> None:
    if ptr_is_null(o) != 0:
        return
    _class_list_remove(o)
    attrs = pcc_gc_load_ptr(o, ptr_add(o, PYCLASSOBJECT_ATTRS_OFFSET))
    if ptr_is_null(attrs) == 0:
        store_ptr(o, PYCLASSOBJECT_ATTRS_OFFSET, null())
        py_decref(attrs)
    # The class owns its bases (py_class_new), as CPython's tp_bases.
    bases = load_ptr(o, PYCLASSOBJECT_BASES_OFFSET)
    if ptr_is_null(bases) == 0:
        store_ptr(o, PYCLASSOBJECT_BASES_OFFSET, null())
        n_bases: int = load_i32(o, PYCLASSOBJECT_N_BASES_OFFSET)
        base_index: int = 0
        while base_index < n_bases:
            base = pcc_gc_load_ptr(bases, ptr_add(bases, base_index * C_POINTER_SIZE))
            if ptr_is_null(base) == 0:
                py_decref(base)
            base_index = base_index + 1
        free(bases)
    mro = load_ptr(o, PYCLASSOBJECT_MRO_OFFSET)
    if ptr_is_null(mro) == 0:
        free(mro)
    methods = load_ptr(o, PYCLASSOBJECT_METHODS_OFFSET)
    if ptr_is_null(methods) == 0:
        free(methods)
    field_names = load_ptr(o, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    if ptr_is_null(field_names) == 0:
        free(field_names)
    # py_class_new copies the name; the static-named builtin object class is
    # immortal and never reaches here.
    name = load_ptr(o, PYCLASSOBJECT_NAME_OFFSET)
    if ptr_is_null(name) == 0:
        free(name)
    # Attribute outcomes are keyed by this address; retire them before a new
    # class can be allocated there or relation cleanup can reenter lookup.
    # The counted relation stays in its authoritative slot across this call.
    _bump_class_attr_cache_epoch()
    # Retire the relation through the existing owning-slot transaction. Its
    # commit detaches before deferred cleanup, without an unrooted raw value
    # spanning a safepoint in the epoch or decref helpers.
    pcc_class_retire_metaclass(o)
    pcc_gc_free_object_memory(o)


def _descriptor_release_slot(owner, offset: int) -> None:
    slot = ptr_add(owner, offset)
    value = pcc_gc_load_ptr(owner, slot)
    store_ptr(owner, offset, null())
    if ptr_is_null(value) == 0:
        py_decref(value)


@c_abi_export("py_descriptor_dealloc")
def py_descriptor_dealloc(o) -> None:
    if ptr_is_null(o) != 0:
        return
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_PROPERTY:
        _descriptor_release_slot(o, PYPROPERTYOBJECT_FGET_OFFSET)
        _descriptor_release_slot(o, PYPROPERTYOBJECT_FSET_OFFSET)
        _descriptor_release_slot(o, PYPROPERTYOBJECT_FDEL_OFFSET)
        _descriptor_release_slot(o, PYPROPERTYOBJECT_DOC_OFFSET)
    elif tag == PY_TYPE_CLASSMETHOD:
        _descriptor_release_slot(o, PYCLASSMETHODOBJECT_FUNC_OFFSET)
    elif tag == PY_TYPE_STATICMETHOD:
        _descriptor_release_slot(o, PYSTATICMETHODOBJECT_FUNC_OFFSET)
    pcc_gc_free_object_memory(o)


@c_abi_export("py_instance_dealloc")
def py_instance_dealloc(o) -> None:
    if ptr_is_null(o) != 0:
        return
    py_user_del_dispatch(o)
    if load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) > 0:
        py_gc_track(o)
        metadata_valid: int = 1
        flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
        store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, flags & ~524288)
        return
    # A resurrected instance keeps its live weakrefs. Only the terminal
    # path clears them, after __del__ and before dropping owned fields.
    py_weakref_invalidate(o)
    if _dealloc_ptr_is_instance(o):
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
        fields_base = ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET)
        i: int = 0
        while i < n_fields:
            v = pcc_gc_load_ptr(
                o,
                ptr_add(fields_base, i * C_POINTER_SIZE),
            )
            if ptr_is_null(v) == 0 and is_tagged_int(v) == 0:
                # Null the slot before decref so a finalizer that re-enters
                # py_instance_dealloc (its __del__ arg-tuple holds self and
                # drops self back to 0 on free) reads NULL and does not
                # double-release this field. Mirrors py_class_dealloc.
                store_ptr(fields_base, i * C_POINTER_SIZE, null())
                py_decref(v)
            i = i + 1
        # Detach before deferred decref/finalizers, including slots-only
        # protocol backing stores. The store owner resolves forwarding and
        # preserves the NULL-before-reentrant-cleanup invariant.
        # Most instances never had a dict: nothing is stored there.
        owner_slot = _instance_reserved_owner_slot(o, cls)
        if ptr_is_null(load_ptr(owner_slot, 0)) == 0:
            pcc_gc_store_ptr(o, owner_slot, null())
        payload_slot = _instance_builtin_payload_slot(o, cls)
        if ptr_is_null(payload_slot) == 0 and ptr_is_null(load_ptr(payload_slot, 0)) == 0:
            payload = pcc_gc_load_ptr(o, payload_slot)
            if (is_tagged_int(payload) == 0
                    and load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_WEAKREF):
                py_weakref_disown(payload)
            pcc_gc_store_ptr(o, payload_slot, null())
        # Release the class (py_instance_new) once its layout is no longer
        # read. Reload it: the releases above may have run code that moved it.
        owner_class = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        store_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET, null())
        if ptr_is_null(owner_class) == 0:
            py_decref(owner_class)
    if pcc_gc_free_dead_instance(o) != 0:
        return
    pcc_gc_note_object_freeing(o)
    py_gc_untrack(o)
    pcc_gc_free_object_memory(o)


# C3 keeps the existing 16-byte MergeSeq head@8/len@12 state. Sequence
# values are owned managed tuple snapshots instead of raw MRO addresses;
# the reserved pointer word is never carried across a safepoint.
def _class_construct_input_roots(bases, count: int):
    if count <= 0:
        return null()
    if ptr_is_null(bases):
        return null()
    handles = malloc(count * C_POINTER_SIZE)
    if ptr_is_null(handles):
        return null()
    memset(handles, 0, count * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    index: int = 0
    while index < count:
        value = load_ptr(bases, index * C_POINTER_SIZE)
        store_ptr(bases, index * C_POINTER_SIZE, value)
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(bases, index * C_POINTER_SIZE))
        if ptr_is_null(handle):
            break
        store_ptr(handles, index * C_POINTER_SIZE, handle)
        index = index + 1
    pcc_py_gc_minor_graph_unlock()
    if index != count:
        _class_construct_input_leave(handles, count)
        return null()
    return handles


def _class_construct_input_leave(handles, count: int) -> None:
    if ptr_is_null(handles):
        return
    index: int = 0
    while index < count:
        handle = load_ptr(handles, index * C_POINTER_SIZE)
        if ptr_is_null(handle) == 0:
            pcc_gc_scheduler_root_unregister_handle(handle)
        index = index + 1
    free(handles)


def _class_construct_tuple_set(roots, target_offset: int, values, value_offset: int, index: int) -> None:
    pcc_py_gc_minor_graph_lock()
    target = pcc_gc_load_ptr(null(), ptr_add(roots, target_offset))
    value = pcc_gc_load_ptr(null(), ptr_add(values, value_offset))
    py_tuple_set_item(target, index, value)
    pcc_py_gc_minor_graph_unlock()


def _class_construct_base(roots, borrowed, index: int) -> None:
    pcc_py_gc_minor_graph_lock()
    bases = pcc_gc_load_ptr(null(), ptr_add(roots, 8))
    value = pcc_gc_load_ptr(bases, ptr_add(bases, 24 + index * C_POINTER_SIZE))
    store_ptr(borrowed, 0, value)
    pcc_py_gc_minor_graph_unlock()


def _class_construct_snapshot(roots, borrowed, count: int) -> None:
    # The owner supplies the current payload only inside the existing graph
    # lease. The resulting ordinary tuple owns each class entry independently
    # of a parent's movable raw MRO allocation.
    pcc_py_gc_minor_graph_lock()
    base = pcc_gc_load_ptr(null(), borrowed)
    payload = load_ptr(base, PYCLASSOBJECT_MRO_OFFSET)
    snapshot = pcc_gc_load_ptr(null(), ptr_add(roots, 32))
    index: int = 0
    while index < count:
        value = pcc_gc_load_ptr(base, ptr_add(payload, index * C_POINTER_SIZE))
        py_tuple_set_item(snapshot, index, value)
        index = index + 1
    pcc_py_gc_minor_graph_unlock()


def _class_construct_pick(roots, borrowed, sequence: int, index: int) -> None:
    pcc_py_gc_minor_graph_lock()
    owners = pcc_gc_load_ptr(null(), ptr_add(roots, 16))
    items = pcc_gc_load_ptr(owners, ptr_add(owners, 24 + sequence * C_POINTER_SIZE))
    value = pcc_gc_load_ptr(items, ptr_add(items, 24 + index * C_POINTER_SIZE))
    store_ptr(borrowed, 0, value)
    pcc_py_gc_minor_graph_unlock()


def _class_construct_equal(roots, borrowed, sequence: int, index: int) -> int:
    pcc_py_gc_minor_graph_lock()
    owners = pcc_gc_load_ptr(null(), ptr_add(roots, 16))
    items = pcc_gc_load_ptr(owners, ptr_add(owners, 24 + sequence * C_POINTER_SIZE))
    value = pcc_gc_load_ptr(items, ptr_add(items, 24 + index * C_POINTER_SIZE))
    candidate = pcc_gc_load_ptr(null(), borrowed)
    result: int = ptr_eq(value, candidate)
    pcc_py_gc_minor_graph_unlock()
    return result


@c_abi_export("pcc_class_note_described_fields")
def _class_note_described_fields(cls) -> None:
    """Mark a new class when a base holds a data descriptor for its field."""
    names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    if ptr_is_null(names) != 0:
        return
    count: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    index: int = 0
    while index < count:
        attribute = _class_attr_lookup_in_mro(cls, load_ptr(names, index * C_POINTER_SIZE))
        if ptr_is_null(attribute) == 0:
            describes: int = 1 if _descriptor_is_data(attribute) else 0
            py_decref(attribute)
            if describes != 0:
                atomic_rmw_i32(
                    "or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _FIELD_MAY_BE_DESCRIPTOR, "relaxed",
                )
                atomic_rmw_i32(
                    "or", global_addr("pcc_class_store_hooks"), 0, _FIELD_MAY_BE_DESCRIPTOR, "release",
                )
                return
        index = index + 1


def _class_construct_finish(roots, borrowed, success: int):
    if success != 0:
        pcc_gc_publish_initialized(pcc_gc_load_ptr(null(), roots))
        result = pcc_gc_load_ptr(null(), roots)
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, 8, null())
    index: int = 4
    while index > 0:
        pcc_gc_store_root(ptr_add(roots, index * C_POINTER_SIZE), null())
        index = index - 1
    if success == 0:
        pcc_gc_store_root(roots, null())
    pcc_gc_frame_leave(borrowed)
    pcc_gc_frame_leave(roots)
    if success == 0:
        return null()
    return pcc_gc_take_slot(roots)


define_global_i32("pcc_class_over_entries_map", 3)


def _class_over_mro_entries(name, bases, n_bases: int, slot_names, n_slots: int, keep_dict: int):
    """The class a statement makes when one of its base values is no class:
    each such value gives way to its ``__mro_entries__``, and the class keeps
    the values the statement wrote as ``__orig_bases__``."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    memset(slots, 0, 3 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_class_over_entries_map"), slots)
    store_ptr(slots, 0, py_tuple_new(n_bases))
    index: int = 0
    while index < n_bases and ptr_is_null(load_ptr(slots, 0)) == 0:
        py_tuple_set_item(load_ptr(slots, 0), index,
                          pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE)))
        index = index + 1
    if ptr_is_null(load_ptr(slots, 0)) == 0:
        store_ptr(slots, C_POINTER_SIZE, py_class_resolve_bases(load_ptr(slots, 0)))
    resolved = load_ptr(slots, C_POINTER_SIZE)
    if ptr_is_null(resolved) == 0:
        items = ptr_add(resolved, PYTUPLEOBJECT_ITEMS_OFFSET)
        count: int = py_tuple_len(resolved)
        if n_slots < 0:
            store_ptr(slots, 2 * C_POINTER_SIZE, _class_new_over_classes(name, items, count))
        else:
            store_ptr(slots, 2 * C_POINTER_SIZE,
                      _class_new_slots_over_classes(name, items, count, slot_names, n_slots, keep_dict))
        if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) == 0:
            if py_class_setattr_raw(load_ptr(slots, 2 * C_POINTER_SIZE), cstr("__orig_bases__"),
                                    load_ptr(slots, 0)) != 0:
                py_cleanup_one_root_preserving_exception(ptr_add(slots, 2 * C_POINTER_SIZE))
    made = load_ptr(slots, 2 * C_POINTER_SIZE)
    store_ptr(slots, 2 * C_POINTER_SIZE, null())
    py_cleanup_one_root_preserving_exception(ptr_add(slots, C_POINTER_SIZE))
    py_cleanup_one_root_preserving_exception(slots)
    pcc_gc_frame_leave(slots)
    return made


def _runtime_bases_are_classes(bases, n_bases: int) -> int:
    index: int = 0
    while index < n_bases:
        if _value_is_class(pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))) == 0:
            return 0
        index = index + 1
    return 1


@c_abi_export("py_class_new_runtime_layout")
def py_class_new_runtime_layout(name, bases, n_bases: int):
    """Create a class whose bases were values when its statement ran.

    A value that is no class stands for its ``__mro_entries__``.
    """
    if _runtime_bases_are_classes(bases, n_bases) == 0:
        return _class_over_mro_entries(name, bases, n_bases, null(), -1, 0)
    return _class_new_over_classes(name, bases, n_bases)


def _class_new_over_classes(name, bases, n_bases: int):
    """The class over ``bases``, classes that only the running program knew.

    Its methods were compiled without the bases' field layout, so its own
    attributes live in the instance dictionary. The instance keeps the
    fields of its bases (_runtime_bases_layout).

    A C extension type among the bases (protobuf's
    ``class GeneratedProtocolMessageType(_message.MessageMeta)``) takes no
    part in the native class: the class body runs into a class built from
    the other bases, which keeps every base in ``__pcc_native_bases__``.
    py_class_finish_native_bases then makes the class CPython's
    type.__new__ makes, a C heap type deriving from the extension type.
    """
    out = stack_alloc(2 * C_POINTER_SIZE)
    layout_n: int = _runtime_bases_layout(name, bases, n_bases, out)
    if layout_n < 0:
        return null()
    fields = load_ptr(out, 0)
    if _runtime_native_base_count(bases, n_bases) != 0:
        native = _runtime_class_over_native_bases(name, bases, n_bases, fields, layout_n)
        free(fields)
        return native
    cls = py_class_new(name, bases, n_bases, fields, layout_n)
    free(fields)
    if ptr_is_null(cls) != 0:
        return cls
    _class_note_layout(cls)
    if layout_n > 0 and _runtime_bases_fields_are_slots(bases, n_bases) != 0:
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _SLOT_FIELDS_CLASS_FLAG, "relaxed")
    _class_mark_builtin_roles(cls)
    if py_err_occurred() != 0:
        py_decref(cls)
        return null()
    return cls


@c_abi_export("py_class_new_runtime_slots_layout")
def py_class_new_runtime_slots_layout(name, bases, n_bases: int, slot_names, n_slots: int, keep_dict: int):
    """``py_class_new_runtime_layout`` for a class that declares ``__slots__``.

    A value that is no class stands for its ``__mro_entries__``.
    """
    if _runtime_bases_are_classes(bases, n_bases) == 0:
        return _class_over_mro_entries(name, bases, n_bases, slot_names, n_slots, keep_dict)
    return _class_new_slots_over_classes(name, bases, n_bases, slot_names, n_slots, keep_dict)


def _class_new_slots_over_classes(name, bases, n_bases: int, slot_names, n_slots: int, keep_dict: int):
    """The class that declares ``__slots__`` over ``bases``, classes that only
    the running program knew.

    Its slots follow the layout of its bases, as CPython lays a slotted
    class out after its base, and its methods reach them by name; a slot a
    base already lays out stays that base's field. Its instances have no
    ``__dict__`` unless its ``__slots__`` lists one or a base gives them
    one: every base must itself be slots-only, as ``object`` is. A C
    extension type among the bases takes the same path as in
    py_class_new_runtime_layout, the slots becoming the native class's
    fields.
    """
    out = stack_alloc(2 * C_POINTER_SIZE)
    layout_n: int = _runtime_bases_layout(name, bases, n_bases, out)
    if layout_n < 0:
        return null()
    layout = load_ptr(out, 0)
    fields = malloc((layout_n + n_slots + 1) * C_POINTER_SIZE)
    if ptr_is_null(fields):
        free(layout)
        py_raise_owned(py_exc_new(19, cstr("class __slots__: out of memory")))
        return null()
    n_fields: int = 0
    while n_fields < layout_n:
        store_ptr(fields, n_fields * C_POINTER_SIZE, load_ptr(layout, n_fields * C_POINTER_SIZE))
        n_fields = n_fields + 1
    free(layout)
    index: int = 0
    while index < n_slots:
        slot = load_ptr(slot_names, index * C_POINTER_SIZE)
        known: int = 0
        position: int = 0
        while position < n_fields:
            if _strs_eq(load_ptr(fields, position * C_POINTER_SIZE), slot) != 0:
                known = 1
            position = position + 1
        if known == 0:
            store_ptr(fields, n_fields * C_POINTER_SIZE, slot)
            n_fields = n_fields + 1
        index = index + 1
    if _runtime_native_base_count(bases, n_bases) != 0:
        native = _runtime_class_over_native_bases(name, bases, n_bases, fields, n_fields)
        free(fields)
        return native
    cls = py_class_new(name, bases, n_bases, fields, n_fields)
    free(fields)
    if ptr_is_null(cls) != 0:
        return cls
    _class_note_layout(cls)
    if _runtime_bases_fields_are_slots(bases, n_bases) != 0:
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _SLOT_FIELDS_CLASS_FLAG, "relaxed")
    _class_mark_builtin_roles(cls)
    if py_err_occurred() != 0:
        py_decref(cls)
        return null()
    if keep_dict == 0:
        py_class_mark_slots_only(cls)
    return cls


def _runtime_bases_fields_are_slots(bases, n_bases: int) -> int:
    """1 when every field run-time ``bases`` lay out is a ``__slots__`` slot:
    each base with fields is slots-only or keeps slot fields itself. Called
    only when every base is a pcc class."""
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET) > 0:
            flags: int = load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET)
            if (flags & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) == 0:
                return 0
        index = index + 1
    return 1


def _runtime_native_base_count(bases, n_bases: int) -> int:
    """How many run-time ``bases`` are C extension types, which
    _runtime_bases_layout has already accepted."""
    native_n: int = 0
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if not _ptr_is_class(base):
            native_n = native_n + 1
        index = index + 1
    return native_n


def _refuse_instance_base(name, bases, n_bases: int, base) -> None:
    """``class name(base)`` for a ``base`` that is no class: the statement
    calls ``type(base)``, whose own TypeError it then reports."""
    kind = py_type_builtin(base)
    args = py_tuple_new(3)
    parents = py_tuple_new(n_bases)
    text = py_str_new(name, strlen(name))
    namespace = py_dict_new()
    made = null()
    if (ptr_is_null(kind) == 0 and ptr_is_null(args) == 0 and ptr_is_null(parents) == 0
            and ptr_is_null(text) == 0 and ptr_is_null(namespace) == 0):
        index: int = 0
        while index < n_bases:
            py_tuple_set_item(parents, index, pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE)))
            index = index + 1
        py_tuple_set_item(args, 0, text)
        py_tuple_set_item(args, 1, parents)
        py_tuple_set_item(args, 2, namespace)
        made = py_obj_call(kind, args, null())
    for_release = stack_alloc(6 * C_POINTER_SIZE)
    store_ptr(for_release, 0, made)
    store_ptr(for_release, 8, namespace)
    store_ptr(for_release, 16, text)
    store_ptr(for_release, 24, parents)
    store_ptr(for_release, 32, args)
    store_ptr(for_release, 40, kind)
    position: int = 0
    while position < 6:
        held = load_ptr(for_release, position * C_POINTER_SIZE)
        if ptr_is_null(held) == 0:
            py_decref(held)
        position = position + 1
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(11, cstr(
            "a class statement whose base is an instance of a class that accepts it is not implemented")))


def _mro_holds(cls, owner) -> int:
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), owner) != 0:
            return 1
        index = index + 1
    return 0


def _slots_owner(cls):
    """The class whose ``__slots__`` lay out the instances of ``cls``, the
    nearest one that adds a slot to those of its bases, or NULL."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        flags: int = load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET)
        if (flags & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) != 0:
            count: int = load_i32(owner, PYCLASSOBJECT_N_FIELDS_OFFSET)
            bases = load_ptr(owner, PYCLASSOBJECT_BASES_OFFSET)
            position: int = 0
            while position < load_i32(owner, PYCLASSOBJECT_N_BASES_OFFSET):
                base = pcc_gc_load_ptr(owner, ptr_add(bases, position * C_POINTER_SIZE))
                if load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET) >= count:
                    count = 0
                position = position + 1
            if count > 0:
                return owner
        index = index + 1
    return null()


def _names_position(names, count: int, name) -> int:
    position: int = 0
    while position < count:
        if _strs_eq(load_ptr(names, position * C_POINTER_SIZE), name) != 0:
            return position
        position = position + 1
    return -1


@c_abi_export("pcc_class_fields_may_move")
def _fields_may_move(base, layout, layout_n: int) -> int:
    """Whether every compiled method of ``base`` finds its fields in
    ``layout``: those of a class that py_class_mark_open_fields has not marked
    address them by position."""
    n_mro: int = load_i32(base, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(base, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(base, ptr_add(mro, index * C_POINTER_SIZE))
        names = load_ptr(owner, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
        count: int = load_i32(owner, PYCLASSOBJECT_N_FIELDS_OFFSET)
        position: int = 0
        while position < count:
            if _names_position(layout, layout_n, load_ptr(names, position * C_POINTER_SIZE)) != position:
                if (load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET) & _FIELDS_OPEN) == 0:
                    return 0
            position = position + 1
        index = index + 1
    return 1


def _class_note_layout(cls) -> None:
    """``cls`` was laid out by _runtime_bases_layout: its own methods find
    fields by name, and no code knows its bases."""
    atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _FIELDS_OPEN | _BASES_OPEN, "relaxed")


def _runtime_bases_layout(name, bases, n_bases: int, out) -> int:
    """The fields of an instance of ``bases``, those of an earlier base first:
    their number, with a new array of their names at ``out`` and behind it
    whether a base keeps one elsewhere; -1 with the exception set. Two bases
    with ``__slots__`` of their own have CPython's lay-out conflict, and so has
    a base whose fields would move although its methods address them by
    position. A C extension type base lays out no field here."""
    room: int = 1
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if _ptr_is_class(base):
            count: int = load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET)
            if count > 0:
                room = room + count
        index = index + 1
    layout = malloc(room * C_POINTER_SIZE)
    if ptr_is_null(layout) != 0:
        py_raise_owned(py_exc_new(19, cstr("class layout: out of memory")))
        return -1
    store_ptr(out, 0, layout)
    store_i64(out, C_POINTER_SIZE, 0)
    layout_n: int = _join_bases_layout(name, bases, n_bases, out)
    if layout_n < 0:
        free(layout)
    return layout_n


def _join_bases_layout(name, bases, n_bases: int, out) -> int:
    layout = load_ptr(out, 0)
    layout_n: int = 0
    slotted = null()
    native_n: int = 0
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if not _ptr_is_class(base):
            if (ptr_is_null(base) == 0 and is_tagged_int(base) == 0
                    and pcc_capi_is_type_object_value(base) != 0):
                native_n = native_n + 1
                index = index + 1
                continue
            _refuse_instance_base(name, bases, n_bases, base)
            return -1
        count: int = load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET)
        names = load_ptr(base, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
        moved: int = 0
        position: int = 0
        while position < count:
            field = load_ptr(names, position * C_POINTER_SIZE)
            found: int = _names_position(layout, layout_n, field)
            if found < 0:
                found = layout_n
                store_ptr(layout, layout_n * C_POINTER_SIZE, field)
                layout_n = layout_n + 1
            if found != position:
                moved = 1
            position = position + 1
        conflict: int = 0
        if moved != 0:
            store_i64(out, C_POINTER_SIZE, 1)
            if _fields_may_move(base, layout, layout_n) == 0:
                conflict = 1
        owner = _slots_owner(base)
        if ptr_is_null(owner) == 0:
            if ptr_is_null(slotted) != 0 or _mro_holds(owner, slotted) != 0:
                slotted = owner
            elif _mro_holds(slotted, owner) == 0:
                conflict = 1
        if conflict != 0:
            py_raise_owned(py_exc_new(3, cstr("multiple bases have instance lay-out conflict")))
            return -1
        index = index + 1
    if native_n != 0 and load_i64(out, C_POINTER_SIZE) != 0:
        # The C heap type made from the native class has one layout.
        py_raise_owned(py_exc_new(3, cstr("multiple bases have instance lay-out conflict")))
        return -1
    return layout_n


def _runtime_class_over_native_bases(name, bases, n_bases: int, layout, layout_n: int):
    """The native class of a class statement with a C extension type base:
    built from its pcc-class bases, recording every base in
    ``__pcc_native_bases__`` for py_class_finish_native_bases."""
    # py_class_new roots its bases before it allocates, so the array of
    # the native class's own bases is read before anything can move.
    own = malloc((n_bases + 1) * C_POINTER_SIZE)
    if ptr_is_null(own):
        py_raise_owned(py_exc_new(10, cstr("out of memory")))
        return null()
    own_n: int = 0
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if _ptr_is_class(base):
            store_ptr(own, own_n * C_POINTER_SIZE, base)
            own_n = own_n + 1
        index = index + 1
    cls = py_class_new(name, own, own_n, layout, layout_n)
    free(own)
    if ptr_is_null(cls) != 0:
        return null()
    every = py_tuple_new(n_bases)
    if ptr_is_null(every) != 0:
        return null()
    index = 0
    while index < n_bases:
        py_tuple_set_item(every, index, pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE)))
        index = index + 1
    status: int = py_class_setattr_raw(cls, cstr("__pcc_native_bases__"), every)
    py_decref(every)
    if status != 0:
        return null()
    return cls


@c_abi_export("py_class_finish_native_bases")
def py_class_finish_native_bases(cls):
    """NEW owner of the class a class statement binds; NULL on error.

    ``cls`` itself, unless py_class_new_runtime_layout recorded a C extension
    type among its bases: then CPython's ``type(name, bases, namespace)`` with
    the namespace the class body filled (pcc_capi_type_from_namespace).
    """
    attrs = py_class_attrs_dict(cls, 0)
    every = null()
    key = null()
    if ptr_is_null(attrs) == 0:
        key = py_str_new(cstr("__pcc_native_bases__"), 20)
        if ptr_is_null(key) != 0:
            return null()
        every = py_dict_get(attrs, key)
    if ptr_is_null(every) != 0:
        if ptr_is_null(key) == 0:
            py_decref(key)
        if py_err_occurred() != 0:
            return null()
        py_incref(cls)
        return cls
    # py_dict_get handed over an owned reference.
    py_dict_del(attrs, key)
    py_decref(key)
    result = pcc_capi_type_from_namespace(load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), every, attrs)
    py_decref(every)
    return result


def _is_final(base) -> int:
    """Whether ``base`` is a builtin type without Py_TPFLAGS_BASETYPE."""
    tag: int = py_builtin_type_class_tag(base)
    if (tag != PY_TYPE_BOOL and tag != PY_TYPE_NONE and tag != PY_TYPE_MEMORYVIEW
            and tag != PY_TYPE_FUNC and tag != PY_TYPE_ELLIPSIS and tag != PY_TYPE_NOTIMPLEMENTED
            and tag != -4 and tag != -5
            # slice, range and the iterators CPython does not name (kinds 5-8).
            and ptr_eq(base, global_load_ptr("pcc_slice_cls")) == 0
            and py_iter_adapter_class_kind(base) < 5
            and py_weakref_is_proxy_class(base) == 0):
        return 0
    return 1


@c_abi_export("py_class_type_flags")
def py_class_type_flags(cls) -> int:
    """``cls.__flags__``: the Py_TPFLAGS bits that describe the class itself,
    not CPython's layout of its instances."""
    flags: int = 0x1000  # READY
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        flags = flags | 0x100  # IMMUTABLETYPE
        if _is_final(cls) == 0:
            flags = flags | 0x400  # BASETYPE
    else:
        flags = flags | 0x4600  # HEAPTYPE, BASETYPE, HAVE_GC
        key = _abc_text(cstr("__abstractmethods__"))
        names = null()
        if ptr_is_null(key) == 0:
            names = py_dict_get(py_class_attrs_dict(cls, 1), key)
            py_decref(key)
        if ptr_is_null(names) == 0:
            if py_obj_truthy(names) != 0:
                flags = flags | 0x100000  # IS_ABSTRACT
            py_decref(names)
    index: int = 0
    while index < load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET):
        base = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), index * C_POINTER_SIZE))
        tag: int = py_builtin_type_class_tag(base)
        if tag == PY_TYPE_INT:
            flags = flags | 0x1000000
        elif tag == PY_TYPE_LIST:
            flags = flags | 0x2000000
        elif tag == PY_TYPE_TUPLE:
            flags = flags | 0x4000000
        elif tag == PY_TYPE_BYTES:
            flags = flags | 0x8000000
        elif tag == PY_TYPE_STR:
            flags = flags | 0x10000000
        elif tag == PY_TYPE_DICT:
            flags = flags | 0x20000000
        elif ptr_eq(base, py_exc_builtin_class(0)) != 0:
            flags = flags | 0x40000000
        elif ptr_eq(base, global_load_ptr("pcc_type_cls_type")) != 0:
            flags = flags | 0x80000000
        index = index + 1
    return flags


@c_abi_export("pcc_class_refuse_final_base")
def _refuse_final_base(base) -> int:
    """-1 with CPython's TypeError when ``base`` is a builtin type without
    Py_TPFLAGS_BASETYPE."""
    if _is_final(base) == 0:
        return 0
    message = stack_alloc(200)
    length: int = _type_new_message_append(message, 0, cstr("type '"))
    if py_weakref_is_proxy_class(base) != 0:
        length = _type_new_message_append(message, length, cstr("weakref."))
    length = _type_new_message_append(message, length, load_ptr(base, PYCLASSOBJECT_NAME_OFFSET))
    length = _type_new_message_append(message, length, cstr("' is not an acceptable base type"))
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))
    return -1


def _refuse_repeated_base(bases, index: int) -> int:
    """-1 with CPython's TypeError when base ``index`` also comes earlier."""
    base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
    earlier: int = 0
    while earlier < index:
        if ptr_eq(pcc_gc_load_ptr(null(), ptr_add(bases, earlier * C_POINTER_SIZE)), base) != 0:
            message = stack_alloc(200)
            length: int = _type_new_message_append(message, 0, cstr("duplicate base class "))
            length = _type_new_message_append(message, length, load_ptr(base, PYCLASSOBJECT_NAME_OFFSET))
            store_i8(message, length, 0)
            py_raise_owned(py_exc_new(3, message))
            return -1
        earlier = earlier + 1
    return 0


def _raise_mro_conflict(roots, borrowed, seqs, nseqs: int) -> None:
    """CPython's TypeError for bases that C3 cannot order. It names the next
    class of every sequence that is not used up."""
    message = stack_alloc(200)
    length: int = _type_new_message_append(
        message, 0, cstr("Cannot create a consistent method resolution order (MRO) for bases "))
    named: int = 0
    index: int = 0
    while index < nseqs:
        head: int = load_i32(seqs, index * 16 + 8)
        if head < load_i32(seqs, index * 16 + 12):
            _class_construct_pick(roots, borrowed, index, head)
            known: int = 0
            earlier: int = 0
            while earlier < index:
                head = load_i32(seqs, earlier * 16 + 8)
                if head < load_i32(seqs, earlier * 16 + 12):
                    if _class_construct_equal(roots, borrowed, earlier, head) != 0:
                        known = 1
                earlier = earlier + 1
            if known == 0:
                if named != 0:
                    length = _type_new_message_append(message, length, cstr(", "))
                base = pcc_gc_load_ptr(null(), borrowed)
                length = _type_new_message_append(message, length, load_ptr(base, PYCLASSOBJECT_NAME_OFFSET))
                named = 1
        index = index + 1
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))


@c_abi_export("pcc_class_mro_holds")
def _class_mro_holds(cls, base) -> int:
    """1 when ``base`` is on the MRO of ``cls``, a class or NULL."""
    if ptr_is_null(cls) != 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), base) != 0:
            return 1
        index = index + 1
    return 0


@c_abi_export("py_class_new")
def py_class_new(name, bases, n_bases: int, field_names, n_fields: int):
    # Fixed frames reuse ordinary tuple/slot contracts; class and MergeSeq
    # public layouts are unchanged. Inputs remain borrowed until copied.
    # The -1 form requests the generic layout without a compact tag.
    # This includes transient MROs and fieldless bootstrap error classes.
    user_tag: int = PY_TYPE_INSTANCE
    if n_fields < 0:
        n_fields = 0
    else:
        user_tag = PY_TYPE_NONE  # to be allocated
    handles = _class_construct_input_roots(bases, n_bases)
    roots = stack_alloc(40)
    memset(roots, 0, 40)
    pcc_gc_frame_enter(global_addr("pcc_class_construct_owned_frame_map"), roots)
    borrowed = stack_alloc(16)
    memset(borrowed, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_class_construct_borrowed_frame_map"), borrowed)
    if n_bases > 0 and ptr_is_null(handles):
        return _class_construct_finish(roots, borrowed, 0)
    base_index: int = 0
    while base_index < n_bases:
        if _class_is_structseq(pcc_gc_load_ptr(null(), ptr_add(bases, base_index * C_POINTER_SIZE))):
            _class_construct_input_leave(handles, n_bases)
            py_raise_owned(py_exc_new(3, cstr("struct sequence type is not an acceptable base type")))
            return _class_construct_finish(roots, borrowed, 0)
        if _refuse_final_base(pcc_gc_load_ptr(null(), ptr_add(bases, base_index * C_POINTER_SIZE))) != 0:
            _class_construct_input_leave(handles, n_bases)
            return _class_construct_finish(roots, borrowed, 0)
        if _refuse_repeated_base(bases, base_index) != 0:
            _class_construct_input_leave(handles, n_bases)
            return _class_construct_finish(roots, borrowed, 0)
        base_index = base_index + 1
    if n_fields > 0 and ptr_is_null(field_names) == 0:
        _share_field_names(bases, n_bases, field_names, n_fields)
    # The class keeps its own copies of its name, bases and field names for
    # its life. type(name, bases, namespace) passes a str's bytes, which die
    # or move with the str.
    own_name = null()
    if ptr_is_null(name) == 0:
        name_size: int = strlen(name) + 1
        own_name = malloc(name_size)
        if ptr_is_null(own_name):
            _class_construct_input_leave(handles, n_bases)
            return _class_construct_finish(roots, borrowed, 0)
        memcpy(own_name, name, name_size)

    c = pcc_gc_alloc(PYCLASSOBJECT_SIZE, PY_TYPE_CLASS, 0)
    store_ptr(roots, 0, c)
    if ptr_is_null(c):
        # No class took ownership of the name copy.
        if ptr_is_null(own_name) == 0:
            free(own_name)
        _class_construct_input_leave(handles, n_bases)
        return _class_construct_finish(roots, borrowed, 0)
    memset(ptr_add(c, PYCLASSOBJECT_NAME_OFFSET), 0, PYCLASSOBJECT_SIZE - PYCLASSOBJECT_NAME_OFFSET)
    store_i64(c, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    store_i32(c, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_CLASS)
    store_ptr(c, PYCLASSOBJECT_NAME_OFFSET, own_name)
    store_i32(c, PYCLASSOBJECT_N_BASES_OFFSET, n_bases)
    store_i32(c, PYCLASSOBJECT_N_FIELDS_OFFSET, n_fields)

    owners = py_tuple_new(n_bases)
    store_ptr(roots, 8, owners)
    if ptr_is_null(owners):
        _class_construct_input_leave(handles, n_bases)
        return _class_construct_finish(roots, borrowed, 0)
    index: int = 0
    while index < n_bases:
        store_ptr(borrowed, 0, pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE)))
        _class_construct_tuple_set(roots, 8, borrowed, 0, index)
        index = index + 1
    _class_construct_input_leave(handles, n_bases)

    if n_bases > 0:
        copied = malloc(n_bases * C_POINTER_SIZE)
        if ptr_is_null(copied):
            return _class_construct_finish(roots, borrowed, 0)
        pcc_py_gc_minor_graph_lock()
        c = pcc_gc_load_ptr(null(), roots)
        owners = pcc_gc_load_ptr(null(), ptr_add(roots, 8))
        inherited = null()
        index = 0
        while index < n_bases:
            base = pcc_gc_load_ptr(owners, ptr_add(owners, 24 + index * C_POINTER_SIZE))
            # A class owns its bases, as CPython's tp_bases does; released in
            # py_class_dealloc.
            py_incref(base)
            store_ptr(copied, index * C_POINTER_SIZE, base)
            candidate = pcc_gc_load_ptr(base, ptr_add(base, PYCLASSOBJECT_METACLASS_OFFSET))
            if ptr_is_null(inherited) != 0 or _class_mro_holds(candidate, inherited) != 0:
                inherited = candidate
            index = index + 1
        # Like the bases, the metaclass is a counted owner on this fresh
        # class, visible even inside __init_subclass__. A metaclass the class
        # statement names replaces it (py_class_set_metaclass).
        if ptr_is_null(inherited) == 0:
            py_incref(inherited)
            store_ptr(c, PYCLASSOBJECT_METACLASS_OFFSET, inherited)
        store_ptr(c, PYCLASSOBJECT_BASES_OFFSET, copied)
        pcc_py_gc_minor_graph_unlock()
    if n_fields > 0 and ptr_is_null(field_names) == 0:
        if 64 <= n_fields and n_fields <= 0x1FFFFFFF:
            copied_fields = _allocate_indexed_field_names(field_names, n_fields)
            if ptr_is_null(copied_fields):
                return _class_construct_finish(roots, borrowed, 0)
        else:
            copied_fields = malloc(n_fields * C_POINTER_SIZE)
            if ptr_is_null(copied_fields):
                return _class_construct_finish(roots, borrowed, 0)
            index = 0
            while index < n_fields:
                store_ptr(copied_fields, index * C_POINTER_SIZE, load_ptr(field_names, index * C_POINTER_SIZE))
                index = index + 1
        c = pcc_gc_load_ptr(null(), roots)
        store_ptr(c, PYCLASSOBJECT_FIELD_NAMES_OFFSET, copied_fields)
    if user_tag == PY_TYPE_NONE:
        user_tag = _alloc_user_tag()
    if user_tag < PY_TYPE_NONE:
        # Exhaustion of compact layout tags is not exhaustion of Python
        # classes. The ordinary instance layout owns its class pointer.
        # Trying to construct RuntimeError here would allocate another tag.
        if atomic_load_i32(global_addr("py_next_user_tag"), 0, "relaxed") == PY_TYPE_CEXT_TAG_BASE:
            user_tag = PY_TYPE_INSTANCE
        else:
            _class_require_result(
                null(), cstr("class type tag allocation"),
                cstr("invalid user class tag counter"),
            )
            return _class_construct_finish(roots, borrowed, 0)
    c = pcc_gc_load_ptr(null(), roots)
    store_i32(c, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET, user_tag)
    n_slots: int = n_fields + 1
    inst_size: int = PYINSTANCEOBJECT_SIZE + n_slots * C_POINTER_SIZE
    if inst_size > 0x7FFFFFFF:
        inst_size = 0x7FFFFFFF
    store_i32(c, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, inst_size)

    tail_len: int = 0
    if n_bases > 0:
        nseqs: int = n_bases + 1
        seqs = malloc(nseqs * 16)
        if ptr_is_null(seqs):
            return _class_construct_finish(roots, borrowed, 0)
        memset(seqs, 0, nseqs * 16)
        sequences = py_tuple_new(nseqs)
        store_ptr(roots, 16, sequences)
        if ptr_is_null(sequences):
            free(seqs)
            return _class_construct_finish(roots, borrowed, 0)
        cap_total: int = n_bases
        index = 0
        while index < n_bases:
            _class_construct_base(roots, borrowed, index)
            base = pcc_gc_load_ptr(null(), borrowed)
            count: int = load_i32(base, PYCLASSOBJECT_N_MRO_OFFSET)
            snapshot = py_tuple_new(count)
            store_ptr(roots, 32, snapshot)
            if ptr_is_null(snapshot):
                free(seqs)
                return _class_construct_finish(roots, borrowed, 0)
            _class_construct_snapshot(roots, borrowed, count)
            _class_construct_tuple_set(roots, 16, roots, 32, index)
            pcc_gc_store_root(ptr_add(roots, 32), null())
            store_i32(seqs, index * 16 + 12, count)
            cap_total = cap_total + count
            index = index + 1
        _class_construct_tuple_set(roots, 16, roots, 8, n_bases)
        store_i32(seqs, n_bases * 16 + 12, n_bases)
        if cap_total <= 0:
            cap_total = 1
        accumulator = py_tuple_new(cap_total)
        store_ptr(roots, 24, accumulator)
        if ptr_is_null(accumulator):
            free(seqs)
            return _class_construct_finish(roots, borrowed, 0)
        merge_done: int = 0
        while merge_done == 0:
            any_remaining: int = 0
            index = 0
            while index < nseqs:
                if load_i32(seqs, index * 16 + 8) < load_i32(seqs, index * 16 + 12):
                    any_remaining = 1
                index = index + 1
            if any_remaining == 0:
                merge_done = 1
            else:
                found: int = 0
                pick: int = 0
                while pick < nseqs and found == 0:
                    head: int = load_i32(seqs, pick * 16 + 8)
                    if head < load_i32(seqs, pick * 16 + 12):
                        _class_construct_pick(roots, borrowed, pick, head)
                        acceptable: int = 1
                        check: int = 0
                        while check < nseqs:
                            if check != pick:
                                tail: int = load_i32(seqs, check * 16 + 8) + 1
                                limit: int = load_i32(seqs, check * 16 + 12)
                                while tail < limit:
                                    if _class_construct_equal(roots, borrowed, check, tail) != 0:
                                        acceptable = 0
                                        tail = limit
                                    tail = tail + 1
                            check = check + 1
                        if acceptable != 0:
                            found = 1
                    pick = pick + 1
                if found == 0:
                    _raise_mro_conflict(roots, borrowed, seqs, nseqs)
                    free(seqs)
                    return _class_construct_finish(roots, borrowed, 0)
                _class_construct_tuple_set(roots, 24, borrowed, 0, tail_len)
                tail_len = tail_len + 1
                index = 0
                while index < nseqs:
                    head = load_i32(seqs, index * 16 + 8)
                    if head < load_i32(seqs, index * 16 + 12):
                        if _class_construct_equal(roots, borrowed, index, head) != 0:
                            store_i32(seqs, index * 16 + 8, head + 1)
                    index = index + 1
        free(seqs)

    root = _object_root()
    store_ptr(borrowed, 8, root)
    append_root: int = 0
    if n_bases == 0:
        if ptr_eq(pcc_gc_load_ptr(null(), roots), pcc_gc_load_ptr(null(), ptr_add(borrowed, 8))) == 0:
            append_root = 1
    mro_len: int = 1 + tail_len + append_root
    mro = malloc(mro_len * C_POINTER_SIZE)
    if ptr_is_null(mro):
        return _class_construct_finish(roots, borrowed, 0)
    pcc_py_gc_minor_graph_lock()
    c = pcc_gc_load_ptr(null(), roots)
    store_ptr(mro, 0, c)
    accumulator = pcc_gc_load_ptr(null(), ptr_add(roots, 24))
    index = 0
    inherited: int = 0
    while index < tail_len:
        value = pcc_gc_load_ptr(accumulator, ptr_add(accumulator, 24 + index * C_POINTER_SIZE))
        store_ptr(mro, (1 + index) * C_POINTER_SIZE, value)
        base_hooks: int = atomic_rmw_i32(
            "or", value, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _HAS_SUBCLASS, "acq_rel"
        )
        inherited = inherited | base_hooks
        index = index + 1
    inherited = inherited & (
        _STORES_MAY_HOOK | _FIELD_MAY_BE_DESCRIPTOR | _HAS_DATA_DESCRIPTOR)
    if inherited != 0:
        atomic_rmw_i32("or", c, PYCLASSOBJECT_STORE_HOOKS_OFFSET, inherited, "relaxed")
    if append_root != 0:
        store_ptr(mro, (mro_len - 1) * C_POINTER_SIZE, pcc_gc_load_ptr(null(), ptr_add(borrowed, 8)))
    store_ptr(c, PYCLASSOBJECT_MRO_OFFSET, mro)
    store_i32(c, PYCLASSOBJECT_N_MRO_OFFSET, mro_len)
    pcc_py_gc_minor_graph_unlock()
    c = pcc_gc_load_ptr(null(), roots)
    exception_base: int = _class_has_exception_base(c)
    payload_bases: int = _class_payload_bases(c) + exception_base
    if exception_base != 0:
        # OSError, ImportError and the others with members of their own.
        own_layouts: int = py_exc_layout_count(c)
        if own_layouts > 1:
            payload_bases = payload_bases + own_layouts
    if payload_bases > 1:
        py_raise_owned(py_exc_new(3, cstr("multiple bases have instance lay-out conflict")))
        return _class_construct_finish(roots, borrowed, 0)
    if payload_bases != 0:
        # One extra traced owner; __dict__ stays at the existing offset.
        store_i32(c, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, inst_size + C_POINTER_SIZE)
    if (inherited & (_FIELD_MAY_BE_DESCRIPTOR | _HAS_DATA_DESCRIPTOR)) == _HAS_DATA_DESCRIPTOR:
        _class_note_described_fields(c)
    # Every class owns its default documentation entry. Otherwise ordinary
    # MRO lookup incorrectly inherits a base's docstring (or reports absence).
    # The completed C3 scratch owner is no longer needed; reuse its rooted slot.
    doc_slot = ptr_add(roots, 4 * C_POINTER_SIZE)
    pcc_gc_store_root(doc_slot, global_load_ptr("py_None"))
    if py_class_write_namespace_slots(roots, cstr("__doc__"), doc_slot, 0) != 0:
        return _class_construct_finish(roots, borrowed, 0)
    if _class_list_add(pcc_gc_load_ptr(null(), roots)) != 0:
        py_raise_owned(py_exc_new(19, cstr("class list allocation failed")))
        return _class_construct_finish(roots, borrowed, 0)
    # A class is a collectable container, as a CPython heap type is: its
    # namespace usually refers back to it (methods, __class__ cells).
    py_gc_track(pcc_gc_load_ptr(null(), roots))
    return _class_construct_finish(roots, borrowed, 1)


@c_abi_export("py_class_new_builtin")
def py_class_new_builtin(name, bases, n_bases: int, field_names, n_fields: int):
    """A class the runtime keeps in a raw global for the whole run, such as a
    builtin type: immortal and untracked, as a CPython static type is. Every
    class a program defines comes from py_class_new and is collectable."""
    # The exception describing an invalid counter must itself remain
    # constructible. A fieldless builtin can use the generic layout too.
    if n_fields == 0:
        counter: int = atomic_load_i32(global_addr("py_next_user_tag"), 0, "relaxed")
        if counter < PY_TYPE_USER_CLASS_START or counter >= PY_TYPE_CEXT_TAG_BASE:
            n_fields = -1
    cls = py_class_new(name, bases, n_bases, field_names, n_fields)
    if ptr_is_null(cls) == 0:
        py_gc_untrack(cls)
        # Immortal; the one collector never moves it.
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
    return cls


# type(name, bases, namespace) protects every operand before allocations.
_CLASS_OBJECTS_NAME = 1
_CLASS_OBJECTS_BASES = 2
_CLASS_OBJECTS_NAMESPACE = 3
_CLASS_OBJECTS_BASE_SNAPSHOT = 4
_CLASS_OBJECTS_BASE_ITEM = 5
_CLASS_OBJECTS_METACLASS = 6
_CLASS_OBJECTS_ATTRS = 7
_CLASS_OBJECTS_KEY = 8
_CLASS_OBJECTS_MODULE = 9
_CLASS_OBJECTS_ABSENT = 10
_CLASS_OBJECTS_KEYWORDS = 11
_CLASS_OBJECTS_RESULT = 12

# py_recursion_runtime's native activation and static code descriptor.
_CLASS_OBJECTS_RECORD_DESC = 16
_CLASS_OBJECTS_DESC_MODULE = 0
define_global_i32("pcc_class_objects_borrowed_map", -5)
define_global_i32("pcc_class_objects_result_map", 1)


def _class_mark_builtin_roles(cls) -> None:
    """Mark a class made at run time for the builtin bases in its MRO, as the
    compiler marks the class of a class statement."""
    if _class_has_exception_base(cls) != 0:
        py_class_mark_exception_subclass(cls)
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 1
    while index < n_mro:
        base = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        flags: int = load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET)
        tag: int = py_builtin_type_class_tag(base)
        if tag == PY_TYPE_DICT or (flags & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
            py_class_mark_dict_subclass(cls)
            if py_err_occurred() != 0:
                return
        if (tag == PY_TYPE_LIST or tag == PY_TYPE_SET or tag == _FROZENSET_CLASS_TAG
                or tag == PY_TYPE_PROPERTY or tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD
                or (flags & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS) != 0):
            py_class_mark_builtin_container_subclass(cls)
            if py_err_occurred() != 0:
                return
        index = index + 1


def _class_new_default_module(slots: c_ptr, tokens: c_ptr) -> int:
    """Copy globals()['__name__'] into the new class before subclass hooks.

    Only the copied namespace matters. An inherited __module__ cannot
    supply this binding, and even an explicit None must win over globals.
    """
    record = py_frame_top()
    if ptr_is_null(record) != 0:
        return 0
    cls = ptr_add(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE)
    if _special_copy(slots, tokens, _CLASS_OBJECTS_ATTRS,
                     ptr_add(load_ptr(cls, 0), PYCLASSOBJECT_ATTRS_OFFSET), 0) != 0:
        return -1
    key = ptr_add(slots, _CLASS_OBJECTS_KEY * C_POINTER_SIZE)
    store_ptr(key, 0, py_str_new(cstr("__module__"), 10))
    if _class_apply_adopt(slots, tokens, _CLASS_OBJECTS_KEY) != 0:
        return -1
    module = ptr_add(slots, _CLASS_OBJECTS_MODULE * C_POINTER_SIZE)
    if py_dict_get_default_slots(ptr_add(slots, _CLASS_OBJECTS_ATTRS * C_POINTER_SIZE),
                                 key, ptr_add(slots, _CLASS_OBJECTS_ABSENT * C_POINTER_SIZE),
                                 module) != 0:
        return -1
    if ptr_is_null(load_ptr(module, 0)) == 0:
        return _special_adopt(slots, tokens, _CLASS_OBJECTS_MODULE)
    desc = load_ptr(record, _CLASS_OBJECTS_RECORD_DESC)
    store_ptr(module, 0, py_module_attr_get(load_ptr(desc, _CLASS_OBJECTS_DESC_MODULE), cstr("__name__")))
    if _special_adopt(slots, tokens, _CLASS_OBJECTS_MODULE) != 0 or py_err_occurred() != 0:
        return -1
    if ptr_is_null(load_ptr(module, 0)) != 0:
        return 0
    return py_class_write_namespace_slots(cls, cstr("__module__"), module, 0)


def _class_declared_slots(slots: c_ptr, tokens: c_ptr) -> int:
    """Leave the namespace's ``__slots__``, or NULL, in the module slot, and
    with ``__slots__`` the namespace's items in the attrs slot."""
    if py_dict_storage_slots(ptr_add(slots, _CLASS_OBJECTS_NAMESPACE * C_POINTER_SIZE),
                             ptr_add(slots, _CLASS_OBJECTS_ATTRS * C_POINTER_SIZE)) != 0:
        return -1
    if _class_apply_adopt(slots, tokens, _CLASS_OBJECTS_ATTRS) != 0:
        return -1
    store_ptr(slots, _CLASS_OBJECTS_KEY * C_POINTER_SIZE, py_str_new(cstr("__slots__"), 9))
    if _class_apply_adopt(slots, tokens, _CLASS_OBJECTS_KEY) != 0:
        return -1
    store_ptr(slots, _CLASS_OBJECTS_MODULE * C_POINTER_SIZE,
              py_dict_get(load_ptr(slots, _CLASS_OBJECTS_ATTRS * C_POINTER_SIZE),
                          load_ptr(slots, _CLASS_OBJECTS_KEY * C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, _CLASS_OBJECTS_MODULE) != 0 or py_err_occurred() != 0:
        return -1
    _special_drop(slots, tokens, _CLASS_OBJECTS_KEY)
    status: int = _class_check_declared_qualname(load_ptr(slots, _CLASS_OBJECTS_ATTRS * C_POINTER_SIZE))
    if status != 0 or ptr_is_null(load_ptr(slots, _CLASS_OBJECTS_MODULE * C_POINTER_SIZE)) != 0:
        _special_drop(slots, tokens, _CLASS_OBJECTS_ATTRS)
    return status


def _class_drop_plain_qualname(cls) -> None:
    """type.__new__ takes ``__qualname__`` out of the namespace. The class
    keeps it there only when it differs from the name."""
    attrs = py_class_attrs_dict(cls, 0)
    key = py_str_new(cstr("__qualname__"), 12)
    if ptr_is_null(attrs) != 0 or ptr_is_null(key) != 0:
        return
    declared = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(declared) != 0:
        return
    text = py_str_payload(declared)
    plain: int = 0
    if ptr_is_null(text) == 0:
        plain = _strs_eq(py_str_utf8(text), load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))
    py_decref(declared)
    if plain != 0:
        displaced = stack_alloc(C_POINTER_SIZE)
        _class_attr_exchange(cls, cstr("__qualname__"), null(), displaced, 0)
        _class_attr_drop_displaced(load_ptr(displaced, 0))


def _class_check_declared_qualname(namespace) -> int:
    """-1, with TypeError set, when ``namespace`` binds ``__qualname__`` to
    something else than a str; 0 otherwise."""
    key = py_str_new(cstr("__qualname__"), 12)
    if ptr_is_null(key) != 0:
        return -1
    declared = py_dict_get(namespace, key)
    py_decref(key)
    if ptr_is_null(declared) != 0:
        return -1 if py_err_occurred() != 0 else 0
    if ptr_is_null(py_str_payload(declared)) == 0:
        py_decref(declared)
        return 0
    shown = py_obj_type_name(declared)
    py_decref(declared)
    parts = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("type __qualname__ must be a str, not "))
    store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
    _super_raise_message(3, parts, 2)
    py_decref(shown)
    return -1


@c_abi_export("pcc_class_slot_field")
def _class_slot_field(class_name, slot):
    """A malloc'd copy of a ``__slots__`` name, private names mangled with
    the class's name. The class keeps it: classes are immortal."""
    owner = class_name
    while load_i8(owner, 0) == 95:
        owner = ptr_add(owner, 1)
    length: int = strlen(slot)
    private: int = 0
    if length > 2 and load_i8(slot, 0) == 95 and load_i8(slot, 1) == 95 and load_i8(owner, 0) != 0:
        if load_i8(slot, length - 1) != 95 or load_i8(slot, length - 2) != 95:
            private = 1
    owner_length: int = strlen(owner)
    field = malloc(length + owner_length + 2)
    if ptr_is_null(field) != 0:
        return field
    position: int = 0
    if private != 0:
        store_i8(field, 0, 95)
        memcpy(ptr_add(field, 1), owner, owner_length)
        position = owner_length + 1
    memcpy(ptr_add(field, position), slot, length + 1)
    return field


def _derives_from_type(cls) -> int:
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0 and py_builtin_type_class_tag(owner) == PY_TYPE_CLASS:
            return 1
        index = index + 1
    return 0


def _refuse_slot(namespace, slot, bases, n_bases: int) -> int:
    """-1 with CPython's exception when a class with this ``namespace`` and
    ``bases`` cannot have the ``__slots__`` name ``slot``."""
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        # An int, bytes or class object has no fixed size. A tuple has none
        # either, but CPython 3.15 puts the slots of a subclass before it.
        if (py_class_number_base(base) == PY_TYPE_INT or py_class_is_bytes_subclass(base) != 0
                or _derives_from_type(base) != 0):
            parts = stack_alloc(3 * C_POINTER_SIZE)
            store_ptr(parts, 0, cstr("arbitrary __slots__ not supported for subtype of '"))
            store_ptr(parts, C_POINTER_SIZE, load_ptr(base, PYCLASSOBJECT_NAME_OFFSET))
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr("'"))
            _super_raise_message(3, parts, 3)
            return -1
        index = index + 1
    bound = py_dict_get(namespace, slot)
    if ptr_is_null(bound) != 0:
        return -1 if py_err_occurred() != 0 else 0
    py_decref(bound)
    if (_strs_eq(py_str_utf8(slot), cstr("__qualname__")) != 0
            or _strs_eq(py_str_utf8(slot), cstr("__classcell__")) != 0):
        return 0
    shown = py_obj_repr(slot)
    if ptr_is_null(shown) == 0:
        conflict = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(conflict, 0, py_str_utf8(shown))
        store_ptr(conflict, C_POINTER_SIZE, cstr(" in __slots__ conflicts with class variable"))
        _super_raise_message(2, conflict, 2)
        py_decref(shown)
    return -1


def _class_new_with_slots(name, bases, n_bases: int, declared, namespace):
    """py_class_new_runtime_slots_layout for ``declared``, the value a class
    namespace has for ``__slots__``: a name or an iterable of names. NULL
    with an exception set when it is neither."""
    names = null()
    if is_tagged_int(declared) == 0 and load_i32(declared, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        names = py_tuple_new(1)
        if ptr_is_null(names) == 0:
            py_tuple_set_item(names, 0, declared)
    else:
        names = py_tuple_from_splat(declared)
    if ptr_is_null(names) != 0:
        return null()
    count: int = py_tuple_len(names)
    fields = malloc((count + 1) * C_POINTER_SIZE)
    kept: int = 0
    keep_dict: int = 0
    failed: int = ptr_is_null(fields)
    index: int = 0
    while index < count and failed == 0:
        item = py_tuple_get(names, index)
        if is_tagged_int(item) != 0 or load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
            shown = py_obj_type_name(item)
            parts = stack_alloc(3 * C_POINTER_SIZE)
            store_ptr(parts, 0, cstr("__slots__ items must be strings, not '"))
            store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr("'"))
            _super_raise_message(3, parts, 3)
            py_decref(shown)
            failed = 1
        else:
            text = py_str_utf8(item)
            if py_str_isidentifier(item) == 0:
                py_raise_owned(py_exc_new(3, cstr("__slots__ must be identifiers")))
                failed = 1
            elif _strs_eq(text, cstr("__dict__")) != 0:
                failed = keep_dict
                if keep_dict != 0:
                    py_raise_owned(py_exc_new(3, cstr("__dict__ slot disallowed: we already got one")))
                keep_dict = 1
            elif _refuse_slot(namespace, item, bases, n_bases) != 0:
                failed = 1
            elif _strs_eq(text, cstr("__weakref__")) == 0:
                field = _class_slot_field(name, text)
                failed = ptr_is_null(field)
                store_ptr(fields, kept * C_POINTER_SIZE, field)
                kept = kept + 1
        py_decref(item)
        index = index + 1
    made = null()
    if failed == 0:
        made = py_class_new_runtime_slots_layout(name, bases, n_bases, fields, kept, keep_dict)
    if ptr_is_null(made) != 0:
        while kept > 0:
            kept = kept - 1
            free(load_ptr(fields, kept * C_POINTER_SIZE))
    if ptr_is_null(fields) == 0:
        free(fields)
    py_decref(names)
    return made


def _class_new_clear_hash(cls) -> int:
    """A namespace with ``__eq__`` and no ``__hash__`` gets ``__hash__ = None``:
    the instances are not hashable (Language Reference 3.3.1)."""
    if _class_own_member(cls, cstr("__eq__")) == 0 or _class_own_member(cls, cstr("__hash__")) != 0:
        return -1 if py_err_occurred() != 0 else 0
    py_class_add_method(cls, cstr("__hash__"), global_load_ptr("py_None"))
    return py_class_setattr_raw(cls, cstr("__hash__"), global_load_ptr("py_None"))


def _class_new_implicit_method(cls, name, of_class: int) -> int:
    """A plain function under one of the names type.__new__ treats specially
    becomes a static method, or a class method."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 0
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return -1
    value = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(value) != 0:
        return 0
    status: int = 0
    if (is_tagged_int(value) == 0 and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC
            and py_func_kind(value) == 0):
        if of_class != 0:
            wrapped = py_classmethod_new(value)
        else:
            wrapped = py_staticmethod_new(value)
        status = -1
        if ptr_is_null(wrapped) == 0:
            status = py_class_setattr_raw(cls, name, wrapped)
            py_decref(wrapped)
    py_decref(value)
    return status


def _class_new_from_objects_body(slots: c_ptr, tokens: c_ptr) -> int:
    name_obj = load_ptr(slots, _CLASS_OBJECTS_NAME * C_POINTER_SIZE)
    if not _ptr_can_have_header(name_obj) or load_i32(name_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("type.__new__() argument 1 must be str")))
        return -1
    bases_obj = load_ptr(slots, _CLASS_OBJECTS_BASES * C_POINTER_SIZE)
    n_bases: int = 0
    bases_kind: int = 0
    if ptr_is_null(bases_obj) != 0 or ptr_eq(bases_obj, global_load_ptr("py_None")) != 0:
        n_bases = 0
    elif _ptr_can_have_header(bases_obj) and load_i32(bases_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        n_bases = py_tuple_len(bases_obj)
        bases_kind = 1
    elif _ptr_can_have_header(bases_obj) and load_i32(bases_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST:
        n_bases = py_list_len(bases_obj)
        bases_kind = 2
    else:
        py_raise_owned(py_exc_new(3, cstr("type.__new__() argument 2 must be tuple")))
        return -1
    if n_bases < 0 or n_bases > 2147483647:
        py_raise_owned(py_exc_new(3, cstr("too many base classes")))
        return -1
    store_ptr(slots, _CLASS_OBJECTS_BASE_SNAPSHOT * C_POINTER_SIZE, py_tuple_new(n_bases))
    if _special_adopt(slots, tokens, _CLASS_OBJECTS_BASE_SNAPSHOT) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _CLASS_OBJECTS_BASE_SNAPSHOT * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("class bases snapshot allocation failed"))
    index: int = 0
    while index < n_bases:
        if bases_kind == 1:
            store_ptr(slots, _CLASS_OBJECTS_BASE_ITEM * C_POINTER_SIZE,
                py_tuple_get(load_ptr(slots, _CLASS_OBJECTS_BASES * C_POINTER_SIZE), index))
        else:
            store_ptr(slots, _CLASS_OBJECTS_BASE_ITEM * C_POINTER_SIZE,
                py_list_get(load_ptr(slots, _CLASS_OBJECTS_BASES * C_POINTER_SIZE), index))
        if _special_adopt(slots, tokens, _CLASS_OBJECTS_BASE_ITEM) != 0:
            return -1
        if not _ptr_is_class(load_ptr(slots, _CLASS_OBJECTS_BASE_ITEM * C_POINTER_SIZE)):
            py_raise_owned(py_exc_new(3, cstr("type.__new__() base must be class")))
            return -1
        py_tuple_set_item(load_ptr(slots, _CLASS_OBJECTS_BASE_SNAPSHOT * C_POINTER_SIZE), index,
                         load_ptr(slots, _CLASS_OBJECTS_BASE_ITEM * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        _special_drop(slots, tokens, _CLASS_OBJECTS_BASE_ITEM)
        index = index + 1
    # The class keeps its name as a C string, so a NUL would truncate it;
    # CPython rejects that name here, after the argument checks above.
    if strlen(py_str_utf8(load_ptr(slots, _CLASS_OBJECTS_NAME * C_POINTER_SIZE))) != load_i64(
            load_ptr(slots, _CLASS_OBJECTS_NAME * C_POINTER_SIZE), PYSTROBJECT_BYTE_LEN_OFFSET):
        py_raise_owned(py_exc_new(2, cstr("type name must not contain null characters")))
        return -1
    # Both name bytes and the tuple's inline item array have independent
    # address leases. Its traced elements remain authoritative to C3. The
    # bases' compiled methods reach their fields by position, so the class
    # keeps their layout, as a class statement with run-time bases does.
    if _class_declared_slots(slots, tokens) != 0:
        return -1
    declared = load_ptr(slots, _CLASS_OBJECTS_MODULE * C_POINTER_SIZE)
    own_name = py_str_utf8(load_ptr(slots, _CLASS_OBJECTS_NAME * C_POINTER_SIZE))
    base_items = ptr_add(load_ptr(slots, _CLASS_OBJECTS_BASE_SNAPSHOT * C_POINTER_SIZE), PYTUPLEOBJECT_ITEMS_OFFSET)
    if ptr_is_null(declared) != 0:
        store_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE,
                  py_class_new_runtime_layout(own_name, base_items, n_bases))
    else:
        store_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE,
                  _class_new_with_slots(own_name, base_items, n_bases, declared,
                                        load_ptr(slots, _CLASS_OBJECTS_ATTRS * C_POINTER_SIZE)))
        _special_drop(slots, tokens, _CLASS_OBJECTS_ATTRS)
        _special_drop(slots, tokens, _CLASS_OBJECTS_MODULE)
    if _special_adopt(slots, tokens, _CLASS_OBJECTS_RESULT) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("class construction failed"))
    _class_mark_builtin_roles(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE))
    if py_err_occurred() != 0:
        return -1
    metatype = load_ptr(slots, _CLASS_OBJECTS_METACLASS * C_POINTER_SIZE)
    if ptr_is_null(metatype) == 0:
        py_class_set_metaclass(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE), metatype)
    status: int = _class_apply_namespace_bound(ptr_add(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE),
                                              ptr_add(slots, _CLASS_OBJECTS_NAMESPACE * C_POINTER_SIZE), 0)
    if status == 0:
        status = _class_new_default_module(slots, tokens)
    if status == 0:
        made = load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE)
        _class_drop_plain_qualname(made)
        status = _class_new_clear_hash(made)
        if status == 0:
            status = _class_new_implicit_method(made, cstr("__new__"), 0)
        if status == 0:
            status = _class_new_implicit_method(made, cstr("__init_subclass__"), 1)
        if status == 0:
            status = _class_new_implicit_method(made, cstr("__class_getitem__"), 1)
    if status == 0:
        status = _class_fill_cell(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE))
    if status != 0:
        # This fresh class has not escaped. Its partially installed namespace
        # may refer back to it, so detach it now instead of leaving the cycle
        # to the collector.
        py_class_abort_definition_slots(ptr_add(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE))
        return status
    # type.__new__ then calls the values' __set_name__ and the parent's
    # __init_subclass__, which can retain the class, so a later error leaves
    # the class intact.
    status = py_class_set_names(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE))
    if status == 0:
        status = py_class_init_subclass(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE),
                                        load_ptr(slots, _CLASS_OBJECTS_KEYWORDS * C_POINTER_SIZE))
    if status == 0:
        # type(name, bases, ns) over an ABCMeta-managed base runs
        # ABCMeta.__new__, so the new class gets its __abstractmethods__.
        status = py_class_init_abc(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE), null(), 0, 0)
    return status


def _class_take_cell(cls, name, displaced) -> int:
    """Move the entry ``name`` of a new class's namespace to ``displaced``.
    1, 0 when there is none, or -1 with an exception set."""
    attrs = py_class_attrs_dict(cls, 0)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(attrs) != 0 or ptr_is_null(key) != 0:
        return 0
    cell = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(cell) != 0:
        return 0
    py_decref(cell)
    return -1 if _class_attr_exchange(cls, name, null(), displaced, 0) != 0 else 1


def _class_fill_cell(cls) -> int:
    """Move ``__classcell__`` out of a new class's namespace and make it the
    ``__class__`` its methods see. 0, or -1 with TypeError set.

    Lazy annotations and aliases read the actual class dict, including
    updates after construction. Fill the cell before descriptor hooks run.
    """
    displaced = stack_alloc(C_POINTER_SIZE)
    found: int = _class_take_cell(cls, cstr("__classdictcell__"), displaced)
    if found > 0:
        status: int = _fill_cell(py_class_attrs_dict(cls, 1), load_ptr(displaced, 0), 1)
        _class_attr_drop_displaced(load_ptr(displaced, 0))
        if status != 0:
            return -1
    if found >= 0:
        found = _class_take_cell(cls, cstr("__classcell__"), displaced)
    if found <= 0:
        return found
    status = _fill_cell(cls, load_ptr(displaced, 0), 0)
    _class_attr_drop_displaced(load_ptr(displaced, 0))
    return status


def _fill_cell(value, cell, namespace: int) -> int:
    """Publish a class or its namespace to a borrowed one-slot closure cell."""
    if (is_tagged_int(cell) != 0 or load_i32(cell, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_LIST
            or py_list_len(cell) != 1):
        shown = py_obj_type_name(cell)
        parts = stack_alloc(3 * C_POINTER_SIZE)
        if namespace != 0:
            store_ptr(parts, 0, cstr("__classdictcell__ must be a nonlocal cell, not <class '"))
        else:
            store_ptr(parts, 0, cstr("__classcell__ must be a nonlocal cell, not <class '"))
        store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("'>"))
        _super_raise_message(3, parts, 3)
        py_decref(shown)
        return -1
    return py_list_setitem(cell, 0, value)


def _namespace_take_cell(attrs, name):
    """Remove the entry ``name`` of the dict ``attrs``: a new reference to its
    value, or NULL without one."""
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return null()
    cell = py_dict_get(attrs, key)
    if ptr_is_null(cell) == 0:
        py_dict_del(attrs, key)
    py_decref(key)
    return cell


@c_abi_export("pcc_class_finish_native_type")
def pcc_class_finish_native_type(cls, attrs, inherits_hook: int, keywords) -> int:
    """type.__new__'s last steps for the C heap type ``cls`` with the
    namespace ``attrs``: its ``__class__`` cell, the ``__set_name__`` hooks,
    and the ``__init_subclass__`` a base other than object defines when
    ``inherits_hook`` is 1. 0, or -1 with the exception set."""
    names = _namespace_take_cell(attrs, cstr("__classdictcell__"))
    status: int = 0
    if ptr_is_null(names) == 0:
        status = _fill_cell(attrs, names, 1)
        py_decref(names)
        if status != 0:
            return -1
    cell = _namespace_take_cell(attrs, cstr("__classcell__"))
    if ptr_is_null(cell) == 0:
        status = _fill_cell(cls, cell, 0)
        py_decref(cell)
    if status != 0 or py_err_occurred() != 0:
        return -1
    if _namespace_set_names(cls, attrs) != 0:
        return -1
    if inherits_hook == 0 and (ptr_is_null(keywords) != 0 or py_dict_len(keywords) == 0):
        return 0
    return _call_init_subclass(cls, keywords)


def _names_native_base(bases) -> int:
    """Whether the tuple ``bases`` holds a C extension type."""
    if not _ptr_can_have_header(bases) or load_i32(bases, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return 0
    found: int = 0
    count: int = py_tuple_len(bases)
    index: int = 0
    while found == 0 and index < count:
        base = py_tuple_get(bases, index)
        if (not _ptr_is_class(base) and ptr_is_null(base) == 0 and is_tagged_int(base) == 0
                and pcc_capi_is_type_object_value(base) != 0):
            found = 1
        py_decref(base)
        index = index + 1
    return found


def _bases_hooked_metaclass(bases):
    """The most derived metaclass of the classes in ``bases`` when a
    ``__new__`` or ``__init__`` of its own makes their subclasses: a new
    reference, or NULL."""
    if not _ptr_can_have_header(bases) or load_i32(bases, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return null()
    found = null()
    count: int = py_tuple_len(bases)
    index: int = 0
    while index < count:
        base = py_tuple_get(bases, index)
        if _ptr_is_class(base):
            candidate = py_class_metaclass(base)
            if ptr_is_null(candidate) == 0:
                if ptr_is_null(found) != 0:
                    found = candidate
                elif _class_mro_holds(candidate, found) != 0:
                    py_decref(found)
                    found = candidate
                else:
                    py_decref(candidate)
        py_decref(base)
        index = index + 1
    if ptr_is_null(found) != 0:
        return null()
    if (ptr_is_null(_class_lookup_in_mro(found, cstr("__new__"))) == 0
            or ptr_is_null(_class_lookup_in_mro(found, cstr("__init__"))) == 0):
        return found
    py_decref(found)
    return null()


@c_abi_export("py_class_new_from_objects")
def py_class_new_from_objects(name_obj, bases_obj, namespace, keywords):
    """``type(name, bases, namespace, **keywords)``. The metaclass the bases
    supply makes the class, as its own ``__new__`` and ``__init__`` may have
    work to do. ``keywords`` is a dict, None or NULL."""
    metaclass = _bases_hooked_metaclass(bases_obj)
    if ptr_is_null(metaclass) != 0:
        if _names_native_base(bases_obj) != 0:
            # The class is a C heap type, which CPython's type.__new__ makes.
            if ptr_is_null(keywords) == 0 and ptr_eq(keywords, global_load_ptr("py_None")) != 0:
                keywords = null()
            return pcc_capi_type_from_objects(name_obj, bases_obj, namespace, keywords)
        return _class_new_from_objects(null(), name_obj, bases_obj, namespace, keywords)
    made = null()
    args = py_tuple_new(3)
    if ptr_is_null(args) == 0:
        py_tuple_set_item(args, 0, name_obj)
        py_tuple_set_item(args, 1, bases_obj)
        py_tuple_set_item(args, 2, namespace)
        if ptr_is_null(keywords) != 0:
            keywords = global_load_ptr("py_None")
        made = py_obj_call(metaclass, args, keywords)
        py_decref(args)
    py_decref(metaclass)
    return made


@c_abi_export("pcc_class_new_from_objects")
def _class_new_from_objects(metatype, name_obj, bases_obj, namespace, keywords):
    borrowed = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, name_obj)
    store_ptr(borrowed, C_POINTER_SIZE, bases_obj)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, namespace)
    store_ptr(borrowed, 3 * C_POINTER_SIZE, metatype)
    if ptr_is_null(keywords) == 0 and ptr_eq(keywords, global_load_ptr("py_None")) != 0:
        keywords = null()
    store_ptr(borrowed, 4 * C_POINTER_SIZE, keywords)
    pcc_gc_frame_enter(global_addr("pcc_class_objects_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_class_objects_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _CLASS_OBJECTS_NAME, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, _CLASS_OBJECTS_BASES, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, _CLASS_OBJECTS_NAMESPACE, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0 and ptr_is_null(load_ptr(borrowed, 3 * C_POINTER_SIZE)) == 0:
            status = _special_copy(slots, tokens, _CLASS_OBJECTS_METACLASS, ptr_add(borrowed, 3 * C_POINTER_SIZE), 1)
        if status == 0 and ptr_is_null(load_ptr(borrowed, 4 * C_POINTER_SIZE)) == 0:
            status = _special_copy(slots, tokens, _CLASS_OBJECTS_KEYWORDS, ptr_add(borrowed, 4 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _class_new_from_objects_body(slots, tokens)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("class construction failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("pcc_class_instances_have_dict")
def _instances_have_dict(base) -> int:
    """Whether the instances of ``base``, a class, have a ``__dict__``."""
    if (load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
        return 0
    if ptr_eq(base, _object_root()) != 0 or ptr_to_int(base) == atomic_load_i64(
            global_addr("pcc_abc_class_bits"), 0, "acquire"):
        return 0
    tag: int = py_builtin_type_class_tag(base)
    return 0 if tag >= PY_TYPE_NONE or tag == _FROZENSET_CLASS_TAG else 1


@c_abi_export("py_class_mark_open_fields")
def py_class_mark_open_fields(cls) -> None:
    """The compiled methods of ``cls`` find its fields in the instances of any
    subclass (py_instance_get_field_named), so one that a running program
    makes may keep them elsewhere."""
    if _ptr_is_class(cls):
        atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _FIELDS_OPEN, "relaxed")


@c_abi_export("py_class_mark_slots_only")
def py_class_mark_slots_only(cls) -> None:
    # A tracked class's header flags are shared with the collectors, so the
    # marker is set atomically, on its own class-specific bit. A metaclass
    # can answer a class statement with another object. A base whose instances
    # have a __dict__ gives this class's instances one as well.
    if not _ptr_is_class(cls):
        return
    bases = load_ptr(cls, PYCLASSOBJECT_BASES_OFFSET)
    index: int = 0
    while index < load_i32(cls, PYCLASSOBJECT_N_BASES_OFFSET):
        if _instances_have_dict(pcc_gc_load_ptr(cls, ptr_add(bases, index * C_POINTER_SIZE))) != 0:
            return
        index = index + 1
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_CLASS_SLOTS_ONLY, "relaxed")


# Set at creation on a class with a run-time base whose fixed fields are all
# ``__slots__`` slots (py_class_new_runtime_slots_layout and the classes that
# take their layout): CPython keeps slot values out of the instance
# ``__dict__``. Bit 27 is an exception-instance role elsewhere and free on
# classes.
_SLOT_FIELDS_CLASS_FLAG = 134217728

# Set once at class creation on a class whose ancestors include a builtin
# exception class; the class call then keeps its constructor arguments as
# ``args`` (BaseException.__new__) by testing this bit. Bit 24 is a function
# role elsewhere and free on classes. Mirrored in py_obj_ops_dispatch.py.
_EXCEPTION_SUBCLASS_CLASS_FLAG = 16777216


@c_abi_export("py_class_mark_exception_subclass")
def py_class_mark_exception_subclass(cls) -> None:
    if ptr_is_null(cls) != 0:
        return
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _EXCEPTION_SUBCLASS_CLASS_FLAG, "relaxed")


@c_abi_export("py_class_mark_valueclass")
def py_class_mark_valueclass(cls) -> None:
    # Every instance is a value, however the class is called: it hashes and
    # compares by its fields, as the boxes the compiler makes do.
    if ptr_is_null(cls) != 0:
        return
    atomic_store_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET, PY_TYPE_VALUEBOX, "release")


@c_abi_export("py_class_mark_dict_subclass")
def py_class_mark_dict_subclass(cls) -> None:
    # PY_FLAG_CLASS_DICT_SUBCLASS: this class subclasses the builtin
    # ``dict``, so dict-inherited item storage / methods are routed to the
    # dict in the instance's payload slot (py_protocol_runtime.py).
    if ptr_is_null(cls) != 0:
        return
    # Special-method lookup reads dict's native namespace under the graph
    # lock, where it cannot build it: publish it before any instance exists.
    _builtin_namespace(2)
    if _class_reserve_payload(cls) == 0:
        py_raise_owned(py_exc_new(3, cstr("class instance layout is already sealed")))
        return
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_CLASS_DICT_SUBCLASS, "relaxed")


@c_abi_export("pcc_class_abc_text")
def _abc_text(text):
    return py_str_new(text, strlen(text))


def _abc_set_text_attr(cls, name, text) -> int:
    value = _abc_text(text)
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, name, value)
    py_decref(value)
    return status


def _abc_set_owned_attr(cls, name, value) -> int:
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, name, value)
    py_decref(value)
    return status


@c_abi_export("py_abc_metaclass")
def py_abc_metaclass():
    """The canonical abc.ABCMeta, a distinct subclass of builtin type."""
    slot = global_addr("pcc_abc_metaclass_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    base = py_builtin_type_for_tag(PY_TYPE_CLASS)
    if ptr_is_null(base) != 0:
        return null()
    bases = stack_alloc(C_POINTER_SIZE)
    store_ptr(bases, 0, base)
    cls = py_class_new_builtin(cstr("ABCMeta"), bases, 1, null(), 0)
    py_decref(base)
    if ptr_is_null(cls) != 0:
        return null()
    if _abc_set_text_attr(cls, cstr("__module__"), cstr("abc")) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("abc.ABCMeta: out of memory")))
        return null()
    if py_abc_metaclass_fill(cls) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("abc.ABCMeta: out of memory")))
        return null()
    installed: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(cls), "acq_rel", "acquire")
    if installed != 0:
        return int_to_ptr(installed)
    return cls


@c_abi_export("py_abc_class")
def py_abc_class():
    """abc.ABC: the helper class whose subclasses are ABCMeta-managed.

    Made once, immortal and untracked like a builtin type, so the result
    needs no owner. Its namespace is CPython's: module ``abc``, an empty
    ``__slots__`` and an empty ``__abstractmethods__``.
    """
    slot = global_addr("pcc_abc_class_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    metaclass = py_abc_metaclass()
    if ptr_is_null(metaclass) != 0:
        return null()
    cls = py_class_new_builtin(cstr("ABC"), null(), 0, null(), 0)
    if ptr_is_null(cls) != 0:
        return null()
    py_class_set_metaclass(cls, metaclass)
    status: int = _abc_set_text_attr(cls, cstr("__module__"), cstr("abc"))
    if status == 0:
        status = _abc_set_text_attr(cls, cstr("__doc__"), cstr(
            "Helper class that provides a standard way to create an ABC using\ninheritance.\n"
        ))
    if status == 0:
        status = _abc_set_owned_attr(cls, cstr("__slots__"), py_tuple_new(0))
    if status == 0:
        status = _abc_set_owned_attr(cls, cstr("__abstractmethods__"), py_frozenset_new())
    if status != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("abc.ABC: out of memory")))
        return null()
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _ABC_MANAGED_CLASS_FLAG, "relaxed")
    installed: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(cls), "acq_rel", "acquire")
    if installed != 0:
        # Another thread published first; this immortal copy stays unseen.
        return int_to_ptr(installed)
    return cls


def _abc_function_is_abstract(function) -> int:
    """``function.__isabstractmethod__`` is true; -1 with an exception set."""
    if ptr_is_null(function) != 0 or is_tagged_int(function) != 0:
        return 0
    if not _ptr_can_have_header(function):
        return 0
    if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return 0
    attrs = pcc_gc_load_ptr(function, ptr_add(function, _FUNC_ATTRS_OFFSET))
    if ptr_is_null(attrs) != 0:
        return 0
    # The function keeps its attribute dictionary under ``__dict__``.
    key = _abc_text(cstr("__dict__"))
    if ptr_is_null(key) != 0:
        return -1
    own = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(own) != 0:
        return -1 if py_err_occurred() != 0 else 0
    key = _abc_text(cstr("__isabstractmethod__"))
    if ptr_is_null(key) != 0:
        py_decref(own)
        return -1
    flag = py_dict_get(own, key)
    py_decref(key)
    py_decref(own)
    if ptr_is_null(flag) != 0:
        return -1 if py_err_occurred() != 0 else 0
    truth: int = py_obj_truthy(flag)
    py_decref(flag)
    return -1 if py_err_occurred() != 0 else truth


@c_abi_export("py_value_is_abstract")
def py_value_is_abstract(value) -> int:
    """_abc_value_is_abstract, for ``__isabstractmethod__`` itself."""
    return _abc_value_is_abstract(value)


def _abc_value_is_abstract(value) -> int:
    """CPython's ``getattr(value, "__isabstractmethod__", False)`` for the
    values a class body binds: a function, a classmethod or staticmethod
    (abstract with its function), a property (abstract when an accessor is)
    and an instance of a class. Other values are not abstract."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    if not _ptr_can_have_header(value):
        return 0
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FUNC:
        return _abc_function_is_abstract(value)
    if tag == PY_TYPE_CLASSMETHOD:
        return _abc_function_is_abstract(
            pcc_gc_load_ptr(value, ptr_add(value, PYCLASSMETHODOBJECT_FUNC_OFFSET)))
    if tag == PY_TYPE_STATICMETHOD:
        return _abc_function_is_abstract(
            pcc_gc_load_ptr(value, ptr_add(value, PYSTATICMETHODOBJECT_FUNC_OFFSET)))
    if tag == PY_TYPE_PROPERTY:
        result: int = _abc_function_is_abstract(
            pcc_gc_load_ptr(value, ptr_add(value, PYPROPERTYOBJECT_FGET_OFFSET)))
        if result == 0:
            result = _abc_function_is_abstract(
                pcc_gc_load_ptr(value, ptr_add(value, PYPROPERTYOBJECT_FSET_OFFSET)))
        if result == 0:
            result = _abc_function_is_abstract(
                pcc_gc_load_ptr(value, ptr_add(value, PYPROPERTYOBJECT_FDEL_OFFSET)))
        return result
    if _is_extension_value(value) or tag == PY_TYPE_INSTANCE or (
            tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        # A C extension's function type, such as Cython's, is one of them.
        flag = py_obj_getattr(value, cstr("__isabstractmethod__"))
        if ptr_is_null(flag) != 0:
            if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
                return -1
            py_clear_exception()
            return 0
        truth: int = py_obj_truthy(flag)
        py_decref(flag)
        return -1 if py_err_occurred() != 0 else truth
    return 0


def _abc_mark_function(function) -> int:
    """abc.abstractmethod: ``function.__isabstractmethod__ = True``. 1 when
    marked, 0 when ``function`` is not a function object, -1 on error."""
    if ptr_is_null(function) != 0 or is_tagged_int(function) != 0:
        return 0
    if not _ptr_can_have_header(function):
        return 0
    if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return 0
    if py_obj_setattr(function, cstr("__isabstractmethod__"), py_bool_from_bit(1)) != 0:
        return -1
    return 1


def _abc_mark_value(value) -> int:
    """Mark the function an abstract class-body value was made from; a
    property's decorated accessor is its first one."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    if not _ptr_can_have_header(value):
        return 0
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FUNC:
        return _abc_mark_function(value)
    if tag == PY_TYPE_CLASSMETHOD:
        return _abc_mark_function(
            pcc_gc_load_ptr(value, ptr_add(value, PYCLASSMETHODOBJECT_FUNC_OFFSET)))
    if tag == PY_TYPE_STATICMETHOD:
        return _abc_mark_function(
            pcc_gc_load_ptr(value, ptr_add(value, PYSTATICMETHODOBJECT_FUNC_OFFSET)))
    if tag == PY_TYPE_PROPERTY:
        result: int = _abc_mark_function(
            pcc_gc_load_ptr(value, ptr_add(value, PYPROPERTYOBJECT_FGET_OFFSET)))
        if result == 0:
            result = _abc_mark_function(
                pcc_gc_load_ptr(value, ptr_add(value, PYPROPERTYOBJECT_FSET_OFFSET)))
        if result == 0:
            result = _abc_mark_function(
                pcc_gc_load_ptr(value, ptr_add(value, PYPROPERTYOBJECT_FDEL_OFFSET)))
        return result
    return 0


@c_abi_export("py_abc_mark_abstract")
def py_abc_mark_abstract(value) -> int:
    """abc.abstractmethod on what a class body's ``def`` made; -1 on error."""
    return _abc_mark_value(value)


def _abc_mark_own(cls, key) -> int:
    """Mark ``cls``'s own namespace value for ``key``; -1 on error."""
    attrs = py_class_attrs_dict(cls, 0)
    value = null()
    if ptr_is_null(attrs) == 0:
        value = py_dict_get(attrs, key)
    if ptr_is_null(value) == 0:
        marked: int = _abc_mark_value(value)
        py_decref(value)
        return -1 if marked < 0 else 0
    if py_err_occurred() != 0:
        return -1
    index: int = _class_method_alias_index(cls, py_str_utf8(key))
    if index < 0:
        return 0
    methods = load_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET)
    marked: int = _abc_mark_value(
        load_ptr(methods, index * PYCLASSMETHOD_SIZE + PYCLASSMETHOD_FUNC_OFFSET))
    return -1 if marked < 0 else 0


def _abc_resolves_abstract(cls, key) -> int:
    """Whether ``getattr(cls, key)`` is abstract: the first MRO entry whose
    namespace defines ``key`` decides. -1 with an exception set."""
    name = py_str_utf8(key)
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    result: int = 0
    found: int = 0
    index: int = 0
    while found == 0 and index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            attrs = py_class_attrs_dict(m, 0)
            value = null()
            if ptr_is_null(attrs) == 0:
                value = py_dict_get(attrs, key)
            if ptr_is_null(value) == 0:
                found = 1
                result = _abc_value_is_abstract(value)
                py_decref(value)
            elif py_err_occurred() != 0:
                found = 1
                result = -1
            else:
                method_index: int = _class_method_alias_index(m, name)
                if method_index >= 0:
                    found = 1
                    methods = load_ptr(m, PYCLASSOBJECT_METHODS_OFFSET)
                    result = _abc_value_is_abstract(load_ptr(
                        methods, method_index * PYCLASSMETHOD_SIZE + PYCLASSMETHOD_FUNC_OFFSET))
                else:
                    namespace_index: int = _builtin_namespace_index(m)
                    if (namespace_index >= 0
                            and _names_contain(_builtin_namespace_names(namespace_index), name) != 0):
                        found = 1
        index = index + 1
    return result


def _abc_names(source):
    """A NEW list of the items of the iterable ``source``, or null."""
    names = py_list_new(0)
    if ptr_is_null(names) != 0:
        return null()
    py_list_extend(names, source)
    if py_err_occurred() != 0:
        py_decref(names)
        return null()
    return names


def _abc_collect_own(cls, abstracts) -> int:
    """Add ``cls``'s own namespace names whose values are abstract."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 0
    keys = _abc_names(attrs)
    if ptr_is_null(keys) != 0:
        return -1
    status: int = 0
    count: int = py_list_len(keys)
    index: int = 0
    while status == 0 and index < count:
        key = py_list_get(keys, index)
        value = py_dict_get(attrs, key)
        if ptr_is_null(value) == 0:
            abstract: int = _abc_value_is_abstract(value)
            py_decref(value)
            if abstract < 0:
                status = -1
            elif abstract > 0:
                py_set_add(abstracts, key)
        elif py_err_occurred() != 0:
            status = -1
        py_decref(key)
        index = index + 1
    py_decref(keys)
    return -1 if status != 0 or py_err_occurred() != 0 else 0


def _abc_collect_base(cls, base, abstracts) -> int:
    """Add the names of ``getattr(base, "__abstractmethods__", ())`` that
    are still abstract on ``cls``."""
    inherited = _class_attr_lookup_in_mro(base, cstr("__abstractmethods__"))
    if ptr_is_null(inherited) != 0:
        return -1 if py_err_occurred() != 0 else 0
    names = _abc_names(inherited)
    py_decref(inherited)
    if ptr_is_null(names) != 0:
        return -1
    status: int = 0
    count: int = py_list_len(names)
    index: int = 0
    while status == 0 and index < count:
        key = py_list_get(names, index)
        abstract: int = _abc_resolves_abstract(cls, key)
        if abstract < 0:
            status = -1
        elif abstract > 0:
            py_set_add(abstracts, key)
        py_decref(key)
        index = index + 1
    py_decref(names)
    return -1 if status != 0 or py_err_occurred() != 0 else 0


@c_abi_export("pcc_class_abc_set_abstract_flag")
def _abc_set_abstract_flag(cls, abstract: int) -> None:
    """CPython's ``type.__abstractmethods__`` setter: object.__new__ refuses
    the class while the set is true. str, tuple, exception and container
    subclasses allocate without that check, so only a class object.__new__
    allocates is marked."""
    if abstract != 0 and _object_allocator_supports_class(cls):
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _ABSTRACT_CLASS_FLAG, "relaxed")
    else:
        atomic_rmw_i32("and", cls, PYOBJECTHEADER_FLAGS_OFFSET, ~_ABSTRACT_CLASS_FLAG, "relaxed")


def _implicit_classmethod_bind(method, cls, name):
    """``method`` (consumed) as called for ``cls``: an implicit class method
    that a three-argument type() namespace left a plain function binds to
    ``cls``; a bound method or another callable is returned unchanged."""
    if ptr_is_null(method) != 0 or py_func_kind(method) != 0:
        return method
    bound = py_instance_bind_method(method, cls, name)
    py_decref(method)
    return bound


def _note_set_name_failure(cls, name, value) -> None:
    """Tell which attribute's ``__set_name__`` raised the current exception."""
    error = py_current_exception()
    if ptr_is_null(error) != 0:
        return
    py_incref(error)
    py_clear_exception()
    shown = py_obj_type_name(value)
    if ptr_is_null(shown) != 0:
        py_clear_exception()
        py_raise_owned(error)
        return
    parts = stack_alloc(7 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("Error calling __set_name__ on '"))
    store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' instance '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, py_str_utf8(name))
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' in '"))
    if _ptr_is_class(cls):
        store_ptr(parts, 5 * C_POINTER_SIZE, _super_class_name(cls))
    else:
        store_ptr(parts, 5 * C_POINTER_SIZE, load_ptr(cls, 32))  # tp_name of a C heap type
    store_ptr(parts, 6 * C_POINTER_SIZE, cstr("'"))
    total: int = 1
    index: int = 0
    while index < 7:
        total = total + strlen(load_ptr(parts, index * C_POINTER_SIZE))
        index = index + 1
    text = malloc(total)
    if ptr_is_null(text) == 0:
        at: int = 0
        index = 0
        while index < 7:
            at = _super_append(text, at, load_ptr(parts, index * C_POINTER_SIZE))
            index = index + 1
        store_i8(text, at, 0)
        note = py_str_new(text, at)
        free(text)
        if ptr_is_null(note) == 0:
            # The entry takes its receiver, then the other arguments' tuple.
            given = py_tuple_new(1)
            args = py_tuple_new(2)
            if ptr_is_null(given) == 0 and ptr_is_null(args) == 0:
                py_tuple_set_item(given, 0, note)
                py_tuple_set_item(args, 0, error)
                py_tuple_set_item(args, 1, given)
                result = _exception_add_note_entry(null(), args)
                if ptr_is_null(result) == 0:
                    py_decref(result)
            if ptr_is_null(args) == 0:
                py_decref(args)
            if ptr_is_null(given) == 0:
                py_decref(given)
            py_decref(note)
    py_decref(shown)
    # The hook's exception outranks a failure to describe it.
    py_clear_exception()
    py_raise_owned(error)


@c_abi_export("py_class_set_names")
def py_class_set_names(cls) -> int:
    """type.__new__'s step before ``__init_subclass__``: each value of the
    class's namespace whose type defines ``__set_name__`` learns the class
    and the name it was bound to.

    Language Reference 3.3.3.6. The hooks see the values the body bound, in
    order, whatever an earlier hook stores in the class. 0, or -1 with the
    hook's exception set.
    """
    if not _ptr_is_class(cls):
        return 0
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return 0
    return _namespace_set_names(cls, attrs)


def _namespace_set_names(cls, attrs) -> int:
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        return -1
    py_dict_update(namespace, attrs)
    names = null()
    if py_err_occurred() == 0:
        names = py_dict_keys(namespace)
    if ptr_is_null(names) != 0:
        py_decref(namespace)
        return -1
    status: int = 0
    count: int = py_list_len(names)
    handled = stack_alloc(8)
    index: int = 0
    while status == 0 and index < count:
        name = py_list_get(names, index)
        value = py_dict_get(namespace, name)
        if ptr_is_null(value) == 0:
            if py_obj_special_state(value, cstr("__set_name__")) != 0:
                store_i64(handled, 0, 0)
                py_user_special_dispatch(
                    value, cstr("__set_name__"), cls, name, 2, 5, null(), handled)
                if py_err_occurred() != 0:
                    _note_set_name_failure(cls, name, value)
                    status = -1
            py_decref(value)
        py_decref(name)
        index = index + 1
    py_decref(names)
    py_decref(namespace)
    return status


@c_abi_export("py_class_init_subclass")
def py_class_init_subclass(cls, keywords) -> int:
    """type.__new__'s last step: ``super(cls, cls).__init_subclass__(**keywords)``.

    Language Reference 3.3.3.2: the parent's hook is the first
    ``__init_subclass__`` in the MRO after ``cls``. ``keywords`` is a dict or
    NULL. object's hook refuses keywords and otherwise does nothing, so
    without any, reaching the root returns without a call. The hook
    is implicitly a class method; a plain function that a three-argument
    type() namespace installed binds to ``cls`` the same way. 0, or -1 with
    the hook's exception set.
    """
    if not _ptr_is_class(cls):
        return 0
    owned_key: int = 0
    key = pcc_cached_name_key(cstr("__init_subclass__"))
    if ptr_is_null(key) != 0:
        key = py_str_new(cstr("__init_subclass__"), 17)
        if ptr_is_null(key) != 0:
            return -1
        owned_key = 1
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    root = global_load_ptr("py_object_root_cache")
    found: int = 0
    failed: int = 0
    j: int = 1
    while found == 0 and failed == 0 and j < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, j * C_POINTER_SIZE))
        if ptr_is_null(m) == 0 and ptr_eq(m, root) == 0:
            attrs = py_class_attrs_dict(m, 0)
            if ptr_is_null(attrs) == 0:
                entry = py_dict_get(attrs, key)
                if ptr_is_null(entry) == 0:
                    py_decref(entry)
                    found = 1
                elif py_err_occurred() != 0:
                    failed = 1
        j = j + 1
    if owned_key != 0:
        py_decref(key)
    if failed != 0:
        return -1
    if found == 0 and (ptr_is_null(keywords) != 0 or py_dict_len(keywords) == 0):
        return 0
    return _call_init_subclass(cls, keywords)


def _call_init_subclass(cls, keywords) -> int:
    """``super(cls, cls).__init_subclass__(**keywords)``."""
    hook = _implicit_classmethod_bind(
        py_super_getattr(cls, cls, cls, cstr("__init_subclass__")), cls, cstr("__init_subclass__"))
    if ptr_is_null(hook) != 0:
        return -1
    args = py_tuple_new(0)
    if ptr_is_null(args) != 0:
        py_decref(hook)
        return -1
    result = py_obj_call(hook, args, keywords)
    py_decref(args)
    py_decref(hook)
    if ptr_is_null(result) != 0:
        return -1
    py_decref(result)
    return 0


@c_abi_export("py_class_getitem")
def py_class_getitem(cls, key):
    """``cls[key]`` when the metaclass defines no ``__getitem__``.

    Language Reference 3.3.5.1: ``cls.__class_getitem__(key)``, implicitly
    a class method (a plain function binds to ``cls``). Without one,
    CPython's TypeError ``type 'C' is not subscriptable``. NEW, or NULL with
    an exception.
    """
    method = py_class_getattr(cls, cstr("__class_getitem__"))
    if ptr_is_null(method) != 0:
        if py_err_occurred() != 0:
            return null()
        # A subclass of dict, list, ... inherits the member of its base.
        mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
        at: int = 1
        while at < load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET):
            alias = py_inherited_generic_alias(pcc_gc_load_ptr(cls, ptr_add(mro, at * C_POINTER_SIZE)), cls, key)
            if ptr_is_null(alias) == 0 or py_err_occurred() != 0:
                return alias
            at = at + 1
        parts = stack_alloc(3 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("type '"))
        store_ptr(parts, C_POINTER_SIZE, _super_class_name(cls))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' is not subscriptable"))
        return _super_raise_message(3, parts, 3)
    method = _implicit_classmethod_bind(method, cls, cstr("__class_getitem__"))
    if ptr_is_null(method) != 0:
        return null()
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        py_decref(method)
        return null()
    py_tuple_set_item(args, 0, key)
    result = py_obj_call(method, args, null())
    py_decref(args)
    py_decref(method)
    return result


@c_abi_export("py_class_init_abc")
def py_class_init_abc(cls, names: c_ptr, n_names: int, root: int) -> int:
    """abc semantics for a class its class statement just created.

    ``names`` holds ``n_names`` C strings: the names whose own namespace
    value the class body decorated with ``abstractmethod``; their functions
    get ``__isabstractmethod__`` as abc.abstractmethod sets it. A class is
    ABCMeta-managed when ``root`` (its metaclass is ABCMeta) or a base is
    managed. A managed class gets ``__abstractmethods__``, computed as
    ABCMeta.__new__ does (Lib/_py_abc.py): its own abstract values and each
    base's abstract names that still resolve to an abstract value on it.
    Returns 0, or -1 with an exception set.
    """
    if not _ptr_is_class(cls):
        return 0
    cls = cls
    status: int = 0
    index: int = 0
    while status == 0 and index < n_names:
        key = _abc_text(load_ptr(names, index * C_POINTER_SIZE))
        if ptr_is_null(key) != 0:
            status = -1
        else:
            status = _abc_mark_own(cls, key)
            py_decref(key)
        index = index + 1
    if status != 0:
        return -1
    managed: int = root
    metaclass = _metaclass(cls)
    if managed == 0 and ptr_is_null(metaclass) == 0:
        # A metaclass passed as an ordinary value, including a rebound
        # global, must be recognized by identity rather than spelling.
        abc_bits: int = atomic_load_i64(global_addr("pcc_abc_metaclass_bits"), 0, "acquire")
        if abc_bits != 0:
            # Test the actual MRO; a user __subclasscheck__ is not involved.
            managed = py_obj_issubclass_real(metaclass, int_to_ptr(abc_bits))
            if managed < 0:
                return -1
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index = 0
    while managed == 0 and index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(m) == 0 and ptr_eq(m, cls) == 0:
            if (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & _ABC_MANAGED_CLASS_FLAG) != 0:
                managed = 1
        index = index + 1
    if managed == 0:
        return 0
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _ABC_MANAGED_CLASS_FLAG, "relaxed")
    if py_class_update_abstractmethods(cls) != 0:
        return -1
    return py_abc_class_created(cls)


@c_abi_export("py_class_update_abstractmethods")
def py_class_update_abstractmethods(cls) -> int:
    """Compute ``__abstractmethods__`` of ``cls``, which ABCMeta manages: 0,
    or -1 with an exception set."""
    abstracts = py_set_new()
    if ptr_is_null(abstracts) != 0:
        return -1
    status: int = _abc_collect_own(cls, abstracts)
    n_bases: int = load_i32(cls, PYCLASSOBJECT_N_BASES_OFFSET)
    bases = load_ptr(cls, PYCLASSOBJECT_BASES_OFFSET)
    index: int = 0
    while status == 0 and index < n_bases:
        base = pcc_gc_load_ptr(cls, ptr_add(bases, index * C_POINTER_SIZE))
        if ptr_is_null(base) == 0:
            status = _abc_collect_base(cls, base, abstracts)
        index = index + 1
    if status == 0:
        py_set_freeze_unpublished(abstracts)
        status = py_class_setattr_raw(cls, cstr("__abstractmethods__"), abstracts)
    if status == 0:
        _abc_set_abstract_flag(cls, 1 if py_obj_len(abstracts) > 0 else 0)
    py_decref(abstracts)
    if status != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("abc: out of memory computing __abstractmethods__")))
        return -1
    return 0


@c_abi_export("py_instance_method_call_direct")
def py_instance_method_call_direct(inst, name, full_args):
    """Call ``inst``'s ``name`` method with ``full_args``, which already holds
    ``inst`` at index 0.

    The general protocol for ``self.foo(a, b)`` on a method some subclass
    overrides costs one MRO walk for ``__getattribute__``, one for
    ``__getattr__``, one field-index scan and one for ``foo`` itself, then
    allocates a bound-method object with a two-element captures tuple; the
    caller allocates an argument tuple; ``_instance_bound_method_entry``
    allocates a *second* tuple to prepend ``self``; and all four objects are
    then refcounted down again.  On pcc1 compiling a module that protocol is
    about 40% of self time, with another 13% in the refcounting and
    deallocation it creates.

    Only use the direct path when the *runtime* receiver still has ordinary
    method lookup. Instance/class mutation can invalidate a compile-time
    class-graph proof, so every uncertain shape uses the general protocol.
    """
    if not _ptr_is_instance(inst):
        return _instance_method_call_fallback(inst, name, full_args)
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return _instance_method_call_fallback(inst, name, full_args)
    if ptr_is_null(_class_lookup_in_mro(cls, cstr("__getattribute__"))) == 0:
        return _instance_method_call_fallback(inst, name, full_args)
    class_attr = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(class_attr) == 0:
        py_decref(class_attr)
        return _instance_method_call_fallback(inst, name, full_args)
    if _lookup_field_index(cls, name) >= 0:
        return _instance_method_call_fallback(inst, name, full_args)
    dyn_slot = _dynamic_attr_slot(inst)
    if ptr_is_null(dyn_slot) == 0:
        dyn = pcc_gc_load_ptr(inst, dyn_slot)
        if ptr_is_null(dyn) == 0:
            return _instance_method_call_fallback(inst, name, full_args)
    func = _class_lookup_in_mro(cls, name)
    if ptr_is_null(func) != 0:
        return _instance_method_call_fallback(inst, name, full_args)
    if (load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC
            or _function_binds_instance(func) == 0):
        return _instance_method_call_fallback(inst, name, full_args)
    return py_func_call_kwargs(func, full_args, null())


@c_abi_export("py_obj_load_method")
def py_obj_load_method(obj, name, out_self):
    return pcc_obj_load_method_by_record(obj, name, out_self, null())


@c_abi_export("pcc_obj_load_method_by_record")
def pcc_obj_load_method_by_record(obj, name, out_self, site):
    """`obj.name` for an immediate positional call, without a bound object.

    When the cached resolution proves `name` is a plain class function that
    nothing on the instance shadows, return that function and store `obj` in
    `*out_self`; `py_obj_call_method` then calls it with `obj` first, which is
    what the bound method would do.  Otherwise `*out_self` stays NULL and the
    ordinary attribute is returned.  Resolution happens here, before the
    caller evaluates arguments, exactly like the attribute load it replaces.
    `site`: that of py_obj_load_method_at (py_class.py), or NULL.
    """
    store_ptr(out_self, 0, null())
    loaded = pcc_class_attr_load_at(obj, name, out_self, null(), site)
    if ptr_is_null(loaded) == 0:
        return loaded
    if _ptr_is_instance(obj):
        cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls) == 0:
            # A method entry is recorded only past the `__getattribute__`
            # check, and any class mutation retires it.
            entry = _attr_res_find(cls, name, _ATTR_RES_METHOD)
            if ptr_is_null(entry) == 0:
                # Method entries hold only verified function objects.
                dyn_slot = _dynamic_attr_slot(obj)
                if ptr_is_null(dyn_slot) != 0 or ptr_is_null(
                    pcc_gc_load_ptr(obj, dyn_slot)
                ) != 0:
                    func = _attr_res_hold(entry)
                    if ptr_is_null(func) == 0:
                        store_ptr(out_self, 0, obj)
                        return func
    return py_obj_getattr_for_call(obj, name, out_self)


@c_abi_export("pcc_call_method_by_words")
def pcc_call_method_by_words(o, name, given, count: int, site):
    """``o.name(...)`` with the ``count`` values at ``given``, at most 3, which
    the caller owns: a NEW result, or NULL when the call raised. The answer 2,
    which no object has for its address, says that the lookup did."""
    # The method, its receiver where it is not bound to it, and the result.
    words = stack_alloc(3 * C_POINTER_SIZE)
    memset(words, 0, 3 * C_POINTER_SIZE)
    receiver_slot = ptr_add(words, C_POINTER_SIZE)
    result_slot = ptr_add(words, 2 * C_POINTER_SIZE)
    store_ptr(words, 0, py_obj_load_method_at(o, name, receiver_slot, site))
    if ptr_is_null(load_ptr(words, 0)) != 0:
        py_attribute_error_if_unset(name)
        return int_to_ptr(2)
    if ptr_is_null(load_ptr(receiver_slot, 0)) != 0:
        receiver_slot = null()
    status: i64 = 0
    if count == 0:
        status = py_obj_call_loaded_method_owned_roots(words, receiver_slot, null(), 0, result_slot)
    else:
        sources = stack_alloc(3 * C_POINTER_SIZE)
        index: int = 0
        while index < count:
            store_ptr(sources, index * C_POINTER_SIZE, ptr_add(given, index * C_POINTER_SIZE))
            index = index + 1
        status = py_obj_call_vector_borrowed_roots(words, receiver_slot, sources, i64(count), result_slot, 1)
    if status < 0:
        py_cleanup_one_root_preserving_exception(words)
        return null()
    py_decref(load_ptr(words, 0))
    return load_ptr(result_slot, 0)


@c_abi_export("py_obj_method_has_native_entry")
def py_obj_method_has_native_entry(obj, name, entry) -> int:
    return pcc_obj_method_has_native_entry_by_record(obj, name, entry, null())


@c_abi_export("pcc_obj_method_has_native_entry_by_record")
def pcc_obj_method_has_native_entry_by_record(obj, name, entry, site) -> int:
    """1 if `obj.name` is a plain method whose native entry is `entry`.

    A caller that expects one class's method asks this about the receiver it
    evaluated, and calls that body directly instead of loading the method.
    It answers from the resolution `py_obj_load_method` records and runs no
    user code. An outcome not recorded yet answers 0: the caller's ordinary
    call then resolves and records it.
    """
    alone: int = pcc_class_has_native_entry_alone(obj, name, entry, site)
    if alone >= 0:
        return alone
    if not _ptr_is_instance(obj):
        return 0
    cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    record = _attr_res_find(cls, name, _ATTR_RES_METHOD)
    if ptr_is_null(record) != 0:
        return 0
    func = load_ptr(record, 16)
    # Offsets 56 and 80 are the native entry and a bound function's receiver.
    if ptr_eq(load_ptr(func, 56), entry) == 0 or ptr_is_null(load_ptr(func, 80)) == 0:
        return 0
    dyn_slot = _dynamic_attr_slot(obj)
    if ptr_is_null(dyn_slot) != 0:
        return 1
    own_dict = pcc_gc_load_ptr(obj, dyn_slot)
    if ptr_is_null(own_dict) != 0:
        return 1
    # The instance's own dict answers before a class function does.
    shadow = stack_alloc(C_POINTER_SIZE)
    store_ptr(shadow, 0, null())
    status: int = pcc_dict_get_name_bytes(own_dict, name, strlen(name), shadow)
    if status == 1:
        py_decref(load_ptr(shadow, 0))
    if status != 0:
        return 0
    return 1


@c_abi_export("py_obj_property_has_native_getter")
def py_obj_property_has_native_getter(obj, name, entry) -> int:
    """1 if `obj.name` is a property whose getter's native entry is `entry`.

    As py_obj_method_has_native_entry, it answers from the recorded
    resolution, so a caller that expects one class's property can call that
    getter's body directly. A property is a data descriptor: nothing the
    instance holds answers before it.
    """
    if not _ptr_is_instance(obj):
        return 0
    cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    record = _attr_res_find(cls, name, _ATTR_RES_DATA_DESCRIPTOR)
    if ptr_is_null(record) != 0 or _no_getattribute_known(cls) == 0:
        return 0
    descriptor = load_ptr(record, 16)
    if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_PROPERTY:
        return 0
    getter = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET))
    if ptr_is_null(getter) != 0 or is_tagged_int(getter) != 0:
        return 0
    if load_i32(getter, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return 0
    # Offsets 56 and 80 are the native entry and a bound function's receiver.
    if ptr_eq(load_ptr(getter, 56), entry) == 0 or ptr_is_null(load_ptr(getter, 80)) == 0:
        return 0
    return 1


define_global_i32("pcc_load_method_snapshot_frame_map", 4)


@c_abi_export("py_obj_load_method_snapshot")
def py_obj_load_method_snapshot(obj, name, out_self, snapshot_slot):
    # The caller registers an empty owning snapshot slot. Resolve exactly
    # once, before argument evaluation. Legacy, malformed and role-bearing
    # functions materialize the old bound object at precisely this boundary.
    if ptr_is_null(snapshot_slot) != 0 or ptr_is_null(load_ptr(snapshot_slot, 0)) == 0:
        _special_error(cstr("invalid method snapshot slot"))
        return null()
    slots = stack_alloc(4 * C_POINTER_SIZE)
    memset(slots, 0, 4 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_load_method_snapshot_frame_map"), slots)
    pcc_gc_store_root(ptr_add(slots, C_POINTER_SIZE), obj)
    store_ptr(slots, 0, py_obj_load_method(load_ptr(slots, C_POINTER_SIZE), name, out_self))
    if ptr_is_null(load_ptr(slots, 0)) == 0 and ptr_is_null(load_ptr(out_self, 0)) == 0:
        store_ptr(slots, 2 * C_POINTER_SIZE, py_func_snapshot_method_captures(load_ptr(slots, 0)))
        if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) == 0:
            pcc_gc_store_root(snapshot_slot, load_ptr(slots, 2 * C_POINTER_SIZE))
        else:
            store_ptr(out_self, 0, null())
            if py_err_occurred() == 0:
                store_ptr(slots, 3 * C_POINTER_SIZE, py_instance_bind_method(
                    load_ptr(slots, 0), load_ptr(slots, C_POINTER_SIZE), name))
            pcc_gc_store_root(slots, null())
            store_ptr(slots, 0, pcc_gc_take_slot(ptr_add(slots, 3 * C_POINTER_SIZE)))
    pcc_gc_store_root(ptr_add(slots, 2 * C_POINTER_SIZE), null())
    pcc_gc_store_root(ptr_add(slots, C_POINTER_SIZE), null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(slots)


@c_abi_export("py_obj_call_method")
def py_obj_call_method(method, self_obj, args):
    """Call what `py_obj_load_method` returned, with positional `args`."""
    if ptr_is_null(self_obj) != 0:
        return py_obj_call(method, args, null())
    handled = stack_alloc(8)
    vector_result = py_func_try_vector_call_method(method, self_obj, args, handled)
    if load_i64(handled, 0) != 0:
        return vector_result
    n: int = 0
    if ptr_is_null(args) == 0:
        n = py_tuple_len(args)
    if n <= _INHERITED_MEMBER_ARGUMENTS and py_err_occurred() == 0:
        result = _call_inherited_member(method, self_obj, args, n, handled)
        if load_i64(handled, 0) != 0:
            return result
    full_args = py_tuple_new(n + 1)
    if ptr_is_null(full_args) != 0:
        return _class_require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("method call argument tuple allocation failed"),
        )
    py_tuple_set_item(full_args, 0, self_obj)
    i: int = 0
    while i < n:
        item = py_tuple_get(args, i)
        py_tuple_set_item(full_args, i + 1, item)
        if ptr_is_null(item) == 0:
            py_decref(item)
        i = i + 1
    out = py_func_call_kwargs(method, full_args, null())
    py_decref(full_args)
    return out


# More arguments than any member takes that pcc_inherited_member_call_roots calls.
_INHERITED_MEMBER_ARGUMENTS = 2


def _call_inherited_member(method, self_obj, args, n: int, handled):
    """py_obj_call_method for a builtin type's member that the class of
    ``self_obj`` inherits. ``handled`` stays 0 when nothing has happened."""
    words = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(words, 0, self_obj)
    store_ptr(words, C_POINTER_SIZE, null())
    sources = stack_alloc(_INHERITED_MEMBER_ARGUMENTS * C_POINTER_SIZE)
    index: int = 0
    while index < n:
        store_ptr(sources, index * C_POINTER_SIZE, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
        index = index + 1
    status: int = int(pcc_inherited_member_call_roots(method, words, sources, i64(n), ptr_add(words, C_POINTER_SIZE)))
    if status <= 0:
        store_i64(handled, 0, 1)
    return null() if status != 0 else load_ptr(words, C_POINTER_SIZE)


@c_abi_export("py_obj_call_loaded_method")
def py_obj_call_loaded_method(method, receiver, args, has_self: int):
    """Call what `py_obj_load_method` loaded for an operand's receiver.

    The compiled caller keeps the receiver, the loaded method and the
    argument tuple in its registered roots and passes them freshly loaded;
    `has_self` says whether `py_obj_load_method` stored the receiver as the
    method's `self`."""
    if has_self == 0:
        return py_obj_call_method(method, null(), args)
    return py_obj_call_method(method, receiver, args)


def _is_class_object(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return 1 if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS else 0


define_global_i32("pcc_call_value_roots_map", 2)
define_global_i32("pcc_class_of_call_map", 1)


@c_abi_export("py_obj_call_value_roots")
def py_obj_call_value_roots(callable_slot, sources, count: i64, result_slot) -> i64:
    # Exact positional compiled function, using its first formal as the
    # first vector-frame word. Non-functions, bound copies, role-bearing
    # functions and mismatched signatures retain the existing slot call.
    # Without arguments ``sources`` is NULL and the frame has no such word.
    if count >= 0 and count <= 8 and py_err_occurred() == 0:
        handled = stack_alloc(8)
        if count == 0:
            result = py_func_try_vector_call_method_roots(
                load_ptr(callable_slot, 0), null(), null(), 0, handled)
        else:
            first = load_ptr(load_ptr(sources, 0), 0)
            result = py_func_try_vector_call_method_roots(
                load_ptr(callable_slot, 0), first, ptr_add(sources, C_POINTER_SIZE), count - 1, handled)
        if load_i64(handled, 0) != 0:
            store_ptr(result_slot, 0, result)
            if ptr_is_null(result) != 0:
                return i64(-1)
            if pcc_gc_publish_owned_root(result_slot) != 0:
                return i64(-1)
            return i64(0)
        if _is_class_object(load_ptr(callable_slot, 0)) != 0:
            direct: int = py_class_call_borrowed_roots(load_ptr(callable_slot, 0), sources, count, result_slot)
            if direct <= 0:
                return i64(direct)
        elif _is_function(load_ptr(callable_slot, 0)) != 0:
            direct = int(pcc_container_method_call_roots(load_ptr(callable_slot, 0), sources, count, result_slot))
            if direct <= 0:
                return i64(direct)
            direct = int(pcc_inherited_member_call_roots(load_ptr(callable_slot, 0), null(), sources, count, result_slot))
            if direct <= 0:
                return i64(direct)
        else:
            direct = py_instance_call_borrowed_roots(load_ptr(callable_slot, 0), sources, count, result_slot)
            if direct <= 0:
                return i64(direct)
    args = stack_alloc(2 * C_POINTER_SIZE)
    memset(args, 0, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_call_value_roots_map"), args)
    status: int = -1
    if count == 0:
        store_ptr(args, 0, py_tuple_new(0))
        if ptr_is_null(load_ptr(args, 0)) == 0:
            status = 0
    else:
        status = py_tuple_from_owned_roots(sources, count, args)
    if status == 0:
        status = py_obj_call_slots(callable_slot, args, null(), result_slot)
    py_tls_exc_swap_slot(ptr_add(args, C_POINTER_SIZE))
    pcc_gc_store_root(args, null())
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(args, C_POINTER_SIZE))
    pcc_gc_frame_leave(args)
    return i64(status)


@c_abi_export("py_obj_call_loaded_method_owned_roots")
def py_obj_call_loaded_method_owned_roots(method_slot, receiver_slot, sources, count: i64, result_slot) -> i64:
    """Invoke an already resolved positional method from distinct owning roots.

    The exact vector adapter borrows the roots. A decline transfers them
    into the original argument tuple and calls the same loaded method.
    The caller retires all source slots, empty or still owned, on either arm.
    """
    if (count < 0 or count > 8 or ptr_is_null(method_slot) != 0
            or ptr_is_null(result_slot) != 0 or ptr_is_null(load_ptr(result_slot, 0)) == 0
            or (count > 0 and ptr_is_null(sources) != 0)):
        return i64(_special_error(cstr("invalid owned method vector roots")))
    receiver = null()
    if ptr_is_null(receiver_slot) == 0:
        receiver = load_ptr(receiver_slot, 0)
    if py_err_occurred() == 0:
        handled = stack_alloc(8)
        result = null()
        store_i64(handled, 0, 0)
        if ptr_is_null(receiver) == 0:
            result = py_func_try_vector_call_method_roots(
                load_ptr(method_slot, 0), receiver, sources, count, handled)
        elif count > 0:
            first = load_ptr(load_ptr(sources, 0), 0)
            result = py_func_try_vector_call_method_roots(
                load_ptr(method_slot, 0), first, ptr_add(sources, C_POINTER_SIZE), count - 1, handled)
        if load_i64(handled, 0) != 0:
            store_ptr(result_slot, 0, result)
            if ptr_is_null(result) != 0 or pcc_gc_publish_owned_root(result_slot) != 0:
                return i64(-1)
            return i64(0)
        direct: int = int(pcc_inherited_member_call_roots(
            load_ptr(method_slot, 0), null() if ptr_is_null(receiver) != 0 else receiver_slot, sources, count, result_slot))
        if direct <= 0:
            return i64(direct)
        # A class that a module or another class names, as `module.Class(...)`.
        if ptr_is_null(receiver) != 0 and _is_class_object(load_ptr(method_slot, 0)) != 0:
            direct = py_class_call_borrowed_roots(load_ptr(method_slot, 0), sources, count, result_slot)
            if direct <= 0:
                return i64(direct)
    args = stack_alloc(2 * C_POINTER_SIZE)
    memset(args, 0, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_call_value_roots_map"), args)
    status: int = -1
    if count == 0:
        store_ptr(args, 0, py_tuple_new(0))
        if ptr_is_null(load_ptr(args, 0)) == 0:
            status = 0
    else:
        status = int(py_tuple_from_owned_roots(sources, count, args))
    if status == 0:
        current_receiver = null()
        if ptr_is_null(receiver_slot) == 0:
            current_receiver = load_ptr(receiver_slot, 0)
        result = py_obj_call_method(load_ptr(method_slot, 0), current_receiver, load_ptr(args, 0))
        store_ptr(result_slot, 0, result)
        status = -1
        if ptr_is_null(result) == 0 and pcc_gc_publish_owned_root(result_slot) == 0:
            status = 0
    py_tls_exc_swap_slot(ptr_add(args, C_POINTER_SIZE))
    pcc_gc_store_root(args, null())
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(args, C_POINTER_SIZE))
    pcc_gc_frame_leave(args)
    return i64(status)


def _is_function(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return 1 if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC else 0


@c_abi_export("py_obj_call_vector_borrowed_roots")
def py_obj_call_vector_borrowed_roots(callable_slot, receiver_slot, sources, count: i64, result_slot, loaded_method: i64) -> i64:
    """Non-consuming invocation using private activation roots.

    The caller proves each source is an authoritative private activation root
    or an individually owned temporary. Neither
    a hit nor a decline consumes any source, including repeated roots.
    """
    if (count <= 0 or count > 8 or ptr_is_null(callable_slot) != 0
            or ptr_is_null(sources) != 0 or ptr_is_null(result_slot) != 0
            or (loaded_method != 0 and loaded_method != 1)):
        return i64(_special_error(cstr("invalid borrowed vector call roots")))
    if ptr_is_null(load_ptr(result_slot, 0)) == 0:
        return _call_with_class_of_root(callable_slot, receiver_slot, sources, count, result_slot)
    receiver = null()
    if ptr_is_null(receiver_slot) == 0:
        receiver = load_ptr(receiver_slot, 0)
    has_receiver: i64 = 0 if ptr_is_null(receiver) != 0 else 1
    if py_err_occurred() == 0:
        handled = stack_alloc(8)
        if (has_receiver != 0 and is_tagged_int(receiver) == 0
                and load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR):
            result = _str_member_call_direct(load_ptr(callable_slot, 0), receiver, sources, int(count), handled)
            if load_i64(handled, 0) != 0:
                store_ptr(result_slot, 0, result)
                if ptr_is_null(result) != 0 or pcc_gc_publish_owned_root(result_slot) != 0:
                    return i64(-1)
                return i64(0)
        if has_receiver != 0:
            result = py_func_try_vector_call_method_roots(
                load_ptr(callable_slot, 0), receiver, sources, count, handled)
        else:
            first = load_ptr(load_ptr(sources, 0), 0)
            result = py_func_try_vector_call_method_roots(
                load_ptr(callable_slot, 0), first, ptr_add(sources, C_POINTER_SIZE), count - 1, handled)
        if load_i64(handled, 0) != 0:
            store_ptr(result_slot, 0, result)
            if ptr_is_null(result) != 0 or pcc_gc_publish_owned_root(result_slot) != 0:
                return i64(-1)
            return i64(0)
        direct: int = 1
        if has_receiver != 0:
            direct = int(pcc_inherited_member_call_roots(
                load_ptr(callable_slot, 0), receiver_slot, sources, count, result_slot))
            if direct <= 0:
                return i64(direct)
        elif _is_class_object(load_ptr(callable_slot, 0)) != 0:
            direct = py_class_call_borrowed_roots(load_ptr(callable_slot, 0), sources, count, result_slot)
            if direct <= 0:
                return i64(direct)
        elif _is_function(load_ptr(callable_slot, 0)) != 0:
            method = load_ptr(callable_slot, 0)
            if count == 2 and (load_i32(method, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_FUNC_NATIVE_MEMBER) != 0:
                direct = int(pcc_number_new_roots(method, sources, result_slot))
                if direct <= 0:
                    return i64(direct)
            direct = int(pcc_container_method_call_roots(load_ptr(callable_slot, 0), sources, count, result_slot))
            if direct <= 0:
                return i64(direct)
            direct = int(pcc_inherited_member_call_roots(load_ptr(callable_slot, 0), null(), sources, count, result_slot))
            if direct <= 0:
                return i64(direct)
        else:
            direct = py_instance_call_borrowed_roots(load_ptr(callable_slot, 0), sources, count, result_slot)
            if direct <= 0:
                return i64(direct)
    # The rest is a function of its own: its loop took the registers that
    # keep the slots above over their calls.
    return _call_with_tuple_of_roots(callable_slot, receiver_slot, sources, count, result_slot, loaded_method, has_receiver)


def _call_with_class_of_root(callable_slot, class_root, sources, count: i64, result_slot) -> i64:
    """py_obj_call_vector_borrowed_roots for a function in a classmethod,
    whose class py_load_method_roots put into the root of the result."""
    if ptr_eq(class_root, result_slot) == 0:
        return i64(_special_error(cstr("invalid borrowed vector call roots")))
    cls = load_ptr(class_root, 0)
    if py_err_occurred() == 0:
        handled = stack_alloc(8)
        result = py_func_try_vector_call_method_roots(load_ptr(callable_slot, 0), cls, sources, count, handled)
        if load_i64(handled, 0) != 0:
            if ptr_is_null(result) != 0:
                py_cleanup_one_root_preserving_exception(result_slot)
                return i64(-1)
            store_ptr(result_slot, 0, result)
            published: i64 = i64(pcc_gc_publish_owned_root(result_slot))
            py_decref(cls)
            return published
    held = stack_alloc(C_POINTER_SIZE)
    store_ptr(held, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_class_of_call_map"), held)
    store_ptr(held, 0, cls)
    store_ptr(result_slot, 0, null())
    status: i64 = py_obj_call_vector_borrowed_roots(callable_slot, held, sources, count, result_slot, 1)
    py_cleanup_one_root_preserving_exception(held)
    pcc_gc_frame_leave(held)
    return status


def _call_with_tuple_of_roots(callable_slot, receiver_slot, sources, count: i64, result_slot, loaded_method: i64,
                              has_receiver: i64) -> i64:
    """py_obj_call_vector_borrowed_roots for a callable that takes its
    arguments in a tuple."""
    args = stack_alloc(2 * C_POINTER_SIZE)
    memset(args, 0, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_call_value_roots_map"), args)
    n: int = int(count)
    store_ptr(args, 0, py_tuple_new(n))
    status: int = -1
    if ptr_is_null(load_ptr(args, 0)) == 0:
        index: int = 0
        while index < n:
            item = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)
            py_tuple_set_item(load_ptr(args, 0), index, item)
            if py_err_occurred() != 0:
                break
            index = index + 1
        if index == n:
            if loaded_method != 0 or has_receiver != 0:
                current_receiver = null()
                if has_receiver != 0:
                    current_receiver = load_ptr(receiver_slot, 0)
                result = py_obj_call_method(load_ptr(callable_slot, 0),
                                            current_receiver, load_ptr(args, 0))
                store_ptr(result_slot, 0, result)
                if ptr_is_null(result) == 0 and pcc_gc_publish_owned_root(result_slot) == 0:
                    status = 0
            elif py_err_occurred() == 0 and _is_function(load_ptr(callable_slot, 0)) != 0:
                # A function without a vector entry: these roots already
                # hold it and its arguments, as py_obj_call_slots's would.
                result = py_func_call_kwargs(load_ptr(callable_slot, 0), load_ptr(args, 0), null())
                store_ptr(result_slot, 0, result)
                if ptr_is_null(result) != 0:
                    _special_error(cstr("call failed without an exception"))
                elif py_err_occurred() != 0:
                    pcc_gc_store_root(result_slot, null())
                elif pcc_gc_publish_owned_root(result_slot) == 0:
                    status = 0
            else:
                status = py_obj_call_slots(callable_slot, args, null(), result_slot)
    py_tls_exc_swap_slot(ptr_add(args, C_POINTER_SIZE))
    pcc_gc_store_root(args, null())
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(args, C_POINTER_SIZE))
    pcc_gc_frame_leave(args)
    return i64(status)


@c_abi_export("py_obj_call_method_kwargs")
def py_obj_call_method_kwargs(method, self_obj, args, kwargs):
    """`py_obj_call_method` with a keywords dict (or NULL).

    `obj.name(a, key=b)` used to bind a method object -- a fresh captures
    tuple and a copied signature per call -- only to call it once.
    """
    if ptr_is_null(self_obj) != 0:
        return py_obj_call(method, args, kwargs)
    handled = stack_alloc(8)
    result = py_func_try_vector_call_keywords(method, self_obj, args, kwargs, null(), handled)
    if load_i64(handled, 0) != 0:
        return result
    made = stack_alloc(C_POINTER_SIZE)
    store_ptr(made, 0, null())
    status: int = int(pcc_inherited_init_call(method, self_obj, args, kwargs, made))
    if status <= 0:
        return null() if status != 0 else load_ptr(made, 0)
    n: int = 0
    if ptr_is_null(args) == 0:
        n = py_tuple_len(args)
    full_args = py_tuple_new(n + 1)
    if ptr_is_null(full_args) != 0:
        return _class_require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("method call argument tuple allocation failed"),
        )
    py_tuple_set_item(full_args, 0, self_obj)
    i: int = 0
    while i < n:
        item = py_tuple_get(args, i)
        py_tuple_set_item(full_args, i + 1, item)
        if ptr_is_null(item) == 0:
            py_decref(item)
        i = i + 1
    out = py_func_call_kwargs(method, full_args, kwargs)
    py_decref(full_args)
    return out


define_global_i32("pcc_immediate_member_map", 5)


@c_abi_export("pcc_immediate_member_one")
def _immediate_member_one(obj, name, value):
    """Immediate obj.name(value), retaining the live lookup across the call.

    The member and receiver are separate. A descriptor result already
    bound by lookup has no extra receiver. The borrowed vector call owns
    the sole fallback, including errors and result publication.
    """
    roots = stack_alloc(5 * C_POINTER_SIZE)
    memset(roots, 0, 5 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_immediate_member_map"), roots)
    method = ptr_add(roots, C_POINTER_SIZE)
    argument = ptr_add(roots, 2 * C_POINTER_SIZE)
    output = ptr_add(roots, 3 * C_POINTER_SIZE)
    error = ptr_add(roots, 4 * C_POINTER_SIZE)
    pcc_gc_store_root(roots, obj)
    pcc_gc_store_root(argument, value)
    receiver = stack_alloc(C_POINTER_SIZE)
    failed: int = 1
    store_ptr(method, 0, py_obj_load_method(load_ptr(roots, 0), name, receiver))
    if ptr_is_null(load_ptr(method, 0)) == 0:
        sources = stack_alloc(C_POINTER_SIZE)
        store_ptr(sources, 0, argument)
        self_slot = null() if ptr_is_null(load_ptr(receiver, 0)) != 0 else roots
        if py_obj_call_vector_borrowed_roots(method, self_slot, sources, 1, output, 1) != 0:
            _special_error(cstr("immediate member call failed without an exception"))
        else:
            failed = 0
    py_tls_exc_swap_slot(error)
    if failed != 0:
        pcc_gc_store_root(output, null())
    pcc_gc_store_root(method, null())
    pcc_gc_store_root(argument, null())
    pcc_gc_store_root(roots, null())
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(roots)
    return pcc_gc_take_slot(output)


define_global_i32("pcc_call_method_snapshot_frame_map", 3)


define_global_i32("pcc_call_keywords_roots_map", 3)


@c_abi_export("py_obj_call_keywords_borrowed_roots")
def py_obj_call_keywords_borrowed_roots(callable_slot, receiver_slot, sources, counts: i64, result_slot, snapshot_slot) -> i64:
    """`py_obj_call_vector_borrowed_roots` for a call with keywords.

    ``sources`` points at the slots of ``counts & 255`` positional values and
    of ``counts >> 8`` keyword values, then has the keywords' names, which are
    exact strings and differ. No source is consumed. Only a call that has no
    vector form gets a tuple and a mapping made for it. ``receiver_slot`` and
    ``snapshot_slot`` may be NULL or empty: the method that a lookup returned
    then is an ordinary value.
    """
    count: int = int(counts) & 255
    named: int = int(counts) >> 8
    if (named <= 0 or count + named > 8 or ptr_is_null(callable_slot) != 0
            or ptr_is_null(sources) != 0 or ptr_is_null(result_slot) != 0
            or ptr_is_null(load_ptr(result_slot, 0)) == 0):
        return i64(_special_error(cstr("invalid borrowed keyword call roots")))
    receiver = null()
    if ptr_is_null(receiver_slot) == 0:
        receiver = load_ptr(receiver_slot, 0)
    snapshot = null()
    if ptr_is_null(snapshot_slot) == 0 and ptr_is_null(receiver) == 0:
        snapshot = load_ptr(snapshot_slot, 0)
    if py_err_occurred() == 0:
        handled = stack_alloc(8)
        result = py_func_try_vector_call_named_roots(
            load_ptr(callable_slot, 0), receiver, sources, counts, snapshot, handled)
        if load_i64(handled, 0) != 0:
            store_ptr(result_slot, 0, result)
            if ptr_is_null(result) != 0 or pcc_gc_publish_owned_root(result_slot) != 0:
                return i64(-1)
            return i64(0)
        if ptr_is_null(receiver) != 0 and _is_class_object(load_ptr(callable_slot, 0)) != 0:
            direct: int = py_class_call_borrowed_roots(load_ptr(callable_slot, 0), sources, counts, result_slot)
            if direct <= 0:
                return i64(direct)
        elif ptr_is_null(receiver) != 0:
            direct = py_instance_call_borrowed_roots(load_ptr(callable_slot, 0), sources, counts, result_slot)
            if direct <= 0:
                return i64(direct)
    # The arguments, the keywords, and the exception while they are released.
    roots = stack_alloc(3 * C_POINTER_SIZE)
    memset(roots, 0, 3 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_call_keywords_roots_map"), roots)
    keywords = ptr_add(roots, C_POINTER_SIZE)
    status: int = -1
    store_ptr(roots, 0, py_tuple_new(count))
    if ptr_is_null(load_ptr(roots, 0)) == 0:
        store_ptr(keywords, 0, py_dict_new())
    if ptr_is_null(load_ptr(keywords, 0)) == 0:
        index: int = 0
        while index < count and py_err_occurred() == 0:
            py_tuple_set_item(load_ptr(roots, 0), index, load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0))
            index = index + 1
        while index < count + named and py_err_occurred() == 0:
            py_dict_set(load_ptr(keywords, 0), load_ptr(sources, (named + index) * C_POINTER_SIZE),
                        load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0))
            index = index + 1
        if py_err_occurred() == 0:
            if ptr_is_null(receiver) != 0:
                status = py_obj_call_slots(callable_slot, roots, keywords, result_slot)
            else:
                if ptr_is_null(snapshot) == 0:
                    result = py_obj_call_method_snapshot(
                        load_ptr(callable_slot, 0), load_ptr(receiver_slot, 0),
                        load_ptr(roots, 0), load_ptr(keywords, 0), load_ptr(snapshot_slot, 0))
                else:
                    result = py_obj_call_method_kwargs(
                        load_ptr(callable_slot, 0), load_ptr(receiver_slot, 0),
                        load_ptr(roots, 0), load_ptr(keywords, 0))
                store_ptr(result_slot, 0, result)
                if ptr_is_null(result) == 0 and pcc_gc_publish_owned_root(result_slot) == 0:
                    status = 0
    error = ptr_add(roots, 2 * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    pcc_gc_store_root(keywords, null())
    pcc_gc_store_root(roots, null())
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(roots)
    return i64(status)


@c_abi_export("py_obj_call_method_snapshot")
def py_obj_call_method_snapshot(method, self_obj, args, kwargs, snapshot):
    if ptr_is_null(self_obj) != 0 or ptr_is_null(snapshot) != 0:
        _special_error(cstr("missing prepared method snapshot"))
        return null()
    handled = stack_alloc(8)
    if ptr_is_null(kwargs) != 0 or ptr_eq(kwargs, global_load_ptr("py_None")) != 0:
        result = py_func_try_vector_call_snapshot(method, self_obj, args, snapshot, handled)
    else:
        result = py_func_try_vector_call_keywords(method, self_obj, args, kwargs, snapshot, handled)
    if load_i64(handled, 0) != 0:
        return result
    slots = stack_alloc(3 * C_POINTER_SIZE)
    memset(slots, 0, 3 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_call_method_snapshot_frame_map"), slots)
    n: int = 0
    if ptr_is_null(args) == 0:
        n = py_tuple_len(args)
    store_ptr(slots, 0, py_tuple_new(n + 1))
    if ptr_is_null(load_ptr(slots, 0)) != 0:
        _class_require_result(null(), cstr("py_tuple_new"), cstr("method call argument tuple allocation failed"))
    else:
        py_tuple_set_item(load_ptr(slots, 0), 0, self_obj)
        i: int = 0
        while i < n and py_err_occurred() == 0:
            store_ptr(slots, C_POINTER_SIZE, py_tuple_get(args, i))
            if ptr_is_null(load_ptr(slots, C_POINTER_SIZE)) != 0:
                break
            py_tuple_set_item(load_ptr(slots, 0), i + 1, load_ptr(slots, C_POINTER_SIZE))
            pcc_gc_store_root(ptr_add(slots, C_POINTER_SIZE), null())
            i = i + 1
        if i == n and py_err_occurred() == 0:
            store_ptr(slots, 2 * C_POINTER_SIZE, py_func_call_kwargs_snapshot(
                method, load_ptr(slots, 0), kwargs, snapshot))
    if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) != 0:
        _class_require_result(null(), cstr("prepared method call"), cstr("method snapshot call returned NULL without exception"))
    pcc_gc_store_root(ptr_add(slots, C_POINTER_SIZE), null())
    pcc_gc_store_root(slots, null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, 2 * C_POINTER_SIZE))


def _instance_method_call_fallback(inst, name, full_args):
    """The general attribute protocol, rebuilding the argument tuple.

    ``full_args`` carries the receiver at index 0 because the fast path wants
    it there; the bound method the general path produces supplies its own, so
    the tail has to be copied out.  This runs only for receivers the fast path
    could not resolve, so the extra tuple is not on any hot path.
    """
    n: int = py_tuple_len(full_args)
    tail = py_tuple_new(n - 1)
    if ptr_is_null(tail) != 0:
        return null()
    i: int = 1
    while i < n:
        item = py_tuple_get(full_args, i)
        py_tuple_set_item(tail, i - 1, item)
        if ptr_is_null(item) == 0:
            py_decref(item)
        i = i + 1
    method = py_obj_getattr(inst, name)
    if ptr_is_null(method) != 0:
        py_decref(tail)
        return null()
    out = py_obj_call(method, tail, null())
    py_decref(method)
    py_decref(tail)
    return out


define_global_i32("pcc_bound_callback_frame_map", 11)


@c_abi_export("pcc_class_special_made")
def _special_made(root):
    """The builtin type at `root`, NEW, or NULL when it may have to be made.

    Its maker puts it there under the lock when it is whole, and nothing takes
    it back. So one thread needs no lock to see it."""
    if pcc_gc_counts_alone() == 0:
        return null()
    made = load_ptr(root, 0)
    if ptr_is_null(made) == 0:
        py_incref(made)
    return made


@c_abi_export("pcc_class_special_open")
def _special_open(slots, tokens, handles) -> int:
    # Root-group state in handles: an owning map in word 0, the checked node
    # in word 1. Both live until close; registration always sees empty roots.
    # The existing mapped-root visitor covers all collectors, including GC0
    # with optional compiler-frame registration disabled.
    memset(slots, 0, 14 * C_POINTER_SIZE)
    memset(tokens, 0, 14 * C_POINTER_SIZE)
    memset(handles, 0, 2 * C_POINTER_SIZE)
    store_i32(handles, 0, 14)
    node = pcc_gc_register_continuation_root_node(handles, slots)
    if ptr_is_null(node) != 0:
        return 0
    store_ptr(handles, C_POINTER_SIZE, node)
    return 14


def _share_field_names(bases, n_bases: int, field_names, n_fields: int) -> None:
    """Take the address that a base has for the name of a field into the table
    of the class statement, whose methods name their fields with it. Those of
    the base, perhaps of another module, find the same address then in the
    class of their object (py_class.py: _field_alone). No name is ever freed."""
    base_index: int = n_bases - 1
    while base_index >= 0:
        # The first base last: the methods of the others are the fewer ones.
        base = pcc_gc_load_ptr(null(), ptr_add(bases, base_index * C_POINTER_SIZE))
        names = null()
        count: int = 0
        if _ptr_is_class(base):
            names = load_ptr(base, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
            count = load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET)
        position: int = 0
        while position < count and position < n_fields:
            name = load_ptr(names, position * C_POINTER_SIZE)
            if ptr_eq(name, load_ptr(field_names, position * C_POINTER_SIZE)) == 0:
                if _strs_eq(name, load_ptr(field_names, position * C_POINTER_SIZE)) != 0:
                    store_ptr(field_names, position * C_POINTER_SIZE, name)
            position = position + 1
        base_index = base_index - 1


def _allocate_indexed_field_names(field_names, n_fields: int):
    # The public field_names pointer still owns its original pointer prefix.
    # An immutable open-addressed index follows that prefix in the same
    # malloc block. Empty buckets use ordinal+1 == 0. The signed count bound
    # at the caller keeps all masks and ordinals in i32 range.
    capacity: int = 1
    while capacity < n_fields * 2:
        capacity = capacity * 2
    pointer_bytes: int = n_fields * C_POINTER_SIZE
    copied = malloc(pointer_bytes + 8 + capacity * 8)
    if ptr_is_null(copied):
        return null()
    memcpy(copied, field_names, pointer_bytes)
    metadata = ptr_add(copied, pointer_bytes)
    mask: int = capacity - 1
    store_i32(metadata, 0, mask)
    table = ptr_add(metadata, 8)
    memset(table, 0, capacity * 8)
    signature_out = stack_alloc(8)
    index: int = 0
    while index < n_fields:
        name = load_ptr(copied, index * C_POINTER_SIZE)
        if ptr_is_null(name) == 0:
            _method_name_signature(name, signature_out)
            signature: int = load_i32(signature_out, 0) & 0xFFFFFFFF
            bucket: int = signature & mask
            while load_i32(table, bucket * 8 + 4) != 0:
                bucket = (bucket + 1) & mask
            store_i32(table, bucket * 8, signature)
            store_i32(table, bucket * 8 + 4, index + 1)
        index = index + 1
    return copied
