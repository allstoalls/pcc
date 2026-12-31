"""pcc-Python runtime ported from the removed C file py_obj_ops_dispatch.c.

Type-tag dispatch for the simpler generic ops. The compare/hash half lives
in py_obj_ops_compare.py.

Public object layouts and type tags come from generated C-header-derived
constants.  This module has private operation tables, but it must not carry a
second numeric copy of the public object ABI in its docstring.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_int32, c_ptr, c_int64, c_void, c_double
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYCLASSOBJECT_FIELD_NAMES_OFFSET,
    PYCLASSOBJECT_METACLASS_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYFLOATOBJECT_VALUE_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL,
    PYCLASSMETHODOBJECT_FUNC_OFFSET,
    PYSTATICMETHODOBJECT_FUNC_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PYPROPERTYOBJECT_FGET_OFFSET,
    PYPROPERTYOBJECT_FSET_OFFSET,
    PYPROPERTYOBJECT_FDEL_OFFSET,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_FLAG_CLASS_SLOTS_ONLY,
    PY_FLAG_EXC_SUPPRESS_CONTEXT,
    PY_FLAG_FUNC_NATIVE_MEMBER,
    PY_FLAG_EXC_UNICODE_PAYLOAD,
    PY_FLAG_EXC_OS_PAYLOAD,
    PY_FLAG_EXC_ARGS_TUPLE,
    PY_FLAG_ITER_DICT,
    PY_FLAG_ITER_SET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_COMPLEX,
    PY_TYPE_CONTINUATION,
    PY_TYPE_COROUTINE,
    PY_TYPE_DICT,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_NOTIMPLEMENTED,
    PY_TYPE_EXC,
    PY_TYPE_FILE,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_ITER,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_NONE,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_THREAD,
    PY_TYPE_THREAD_CONDITION,
    PY_TYPE_THREAD_EVENT,
    PY_TYPE_THREAD_LOCK,
    PY_TYPE_THREAD_RLOCK,
    PY_TYPE_THREAD_SEMAPHORE,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_VIRTUAL_THREAD,
    PY_TYPE_VTHREAD_CHANNEL,
    PY_TYPE_WEAKREF,
)
from pcc.unsafe import (
    load_f64,
    untag_int,
    store_ptr,
    stack_alloc,
    memset,
    define_global_i32,
    define_global_i64_array,
    atomic_load_i32,
    atomic_load_i64,
    atomic_store_i64,
    atomic_cas_i64,
    atomic_rmw_i32,
    call_ptr1,
    call_ptr2,
    cstr,
    define_global_null_ptr_array,
    define_global_ptr_null,
    define_global_struct_words,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i32,
    store_i64,
    store_i8,
    strlen,
    unsigned_div_i64,
    untag_int,
)

pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy_borrowed_lease = extern("pcc_gc_root_copy_borrowed_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_lease = extern("pcc_gc_root_copy_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_foreign_lease_acquire = extern("pcc_gc_foreign_lease_acquire", (c_ptr,), c_int64)
pcc_gc_foreign_lease_release = extern("pcc_gc_foreign_lease_release", (c_ptr, c_int64), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_dict_update_slots = extern("py_dict_update_slots", (c_ptr, c_ptr), c_int64)
py_set_union = extern("py_set_union", (c_ptr, c_ptr), c_ptr)

py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_obj_mul_slots = extern("py_obj_mul_slots", (c_ptr, c_ptr, c_ptr), c_int64)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
strncmp = extern("strncmp", (c_ptr, c_ptr, c_int64), c_int32)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_as_int_object = extern("py_obj_as_int_object", (c_ptr, c_int64), c_ptr)
py_obj_as_int_object_args = extern("py_obj_as_int_object_args", (c_ptr, c_ptr), c_ptr)
py_bytes_decode_with_encoding = extern("py_bytes_decode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_encode_with_encoding = extern("py_str_encode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_memoryview_getattr = extern("py_memoryview_getattr", (c_ptr, c_ptr), c_ptr)
py_memoryview_len = extern("py_memoryview_len", (c_ptr,), c_int64)
py_memoryview_new = extern("py_memoryview_new", (c_ptr,), c_ptr)
py_memoryview_setitem = extern("py_memoryview_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)
py_bytearray_subclass_from_bytes = extern("py_bytearray_subclass_from_bytes", (c_ptr, c_ptr), c_ptr)
py_bytearray_pop = extern("py_bytearray_pop", (c_ptr, c_ptr), c_ptr)
py_bytearray_append = extern("py_bytearray_append", (c_ptr, c_ptr), c_ptr)
py_bytearray_extend = extern("py_bytearray_extend", (c_ptr, c_ptr), c_ptr)
py_bytearray_insert = extern("py_bytearray_insert", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytearray_reverse = extern("py_bytearray_reverse", (c_ptr,), c_void)
py_complex_from_parts = extern("py_complex_from_parts", (c_ptr, c_ptr), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_sequence_index_i64 = extern("py_sequence_index_i64", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_obj_index_slots = extern("py_obj_index_slots", (c_ptr, c_ptr), c_int64)
py_slice_index_i64 = extern("py_slice_index_i64", (c_ptr, c_int64), c_int64)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_search_bound_i64 = extern("py_search_bound_i64", (c_ptr,), c_int64)
py_bytes_find_range = extern("py_bytes_find_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)

py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_type_new = extern("py_str_type_new", (), c_ptr)
py_str_getattr = extern("py_str_getattr", (c_ptr, c_ptr), c_ptr)
py_bytes_type_new = extern("py_bytes_type_new", (c_int64,), c_ptr)
py_bytes_getattr = extern("py_bytes_getattr", (c_ptr, c_ptr), c_ptr)
py_number_type_new = extern("py_number_type_new", (c_int64,), c_ptr)
py_number_getattr = extern("py_number_getattr", (c_ptr, c_ptr, c_int64), c_ptr)
py_builtin_exception_member = extern("py_builtin_exception_member", (c_ptr, c_ptr), c_ptr)
py_str_index = extern("py_str_index", (c_ptr, c_ptr), c_ptr)
py_str_count = extern("py_str_count", (c_ptr, c_ptr), c_int64)
py_str_count_range = extern(
    "py_str_count_range", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
pcc_list_item_alone = extern("pcc_list_item_alone", (c_ptr, c_int64), c_ptr)
pcc_list_store_alone = extern("pcc_list_store_alone", (c_ptr, c_int64, c_ptr), c_int64)
py_list_set = extern("py_list_set", (c_ptr, c_int64, c_ptr), c_void)
py_list_setitem = extern("py_list_setitem", (c_ptr, c_int64, c_ptr), c_int64)
py_list_pop = extern("py_list_pop", (c_ptr, c_int64), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_del_slice = extern("py_list_del_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_slice = extern("py_obj_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_set_slice = extern("py_obj_set_slice", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_list_concat = extern("py_list_concat", (c_ptr, c_ptr), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_list_extend_items = extern("py_list_extend_items", (c_ptr, c_ptr), c_void)
py_list_insert = extern("py_list_insert", (c_ptr, c_int64, c_ptr), c_void)
py_list_remove = extern("py_list_remove", (c_ptr, c_ptr), c_void)
py_list_index_range = extern("py_list_index_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_list_count = extern("py_list_count", (c_ptr, c_ptr), c_int64)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)

py_property_new_doc = extern("py_property_new_doc", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_property_doc = extern("py_property_doc", (c_ptr,), c_ptr)
py_property_set_doc = extern("py_property_set_doc", (c_ptr, c_ptr), c_void)
py_classmethod_new = extern("py_classmethod_new", (c_ptr,), c_ptr)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)

py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tuple_concat = extern("py_tuple_concat", (c_ptr, c_ptr), c_ptr)
py_tuple_from_list = extern("py_tuple_from_list", (c_ptr,), c_ptr)

py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_subclass_getattr = extern("py_dict_subclass_getattr", (c_ptr, c_ptr), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_dict_delitem = extern("py_dict_delitem", (c_ptr, c_ptr), c_int64)
py_dict_get_default_slots = extern("py_dict_get_default_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_getitem = extern("py_dict_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_popitem = extern("py_dict_popitem", (c_ptr,), c_ptr)
py_dict_take = extern("py_dict_take", (c_ptr, c_ptr), c_ptr)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_dict_setdefault_slots = extern("py_dict_setdefault_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_copy_copy = extern("py_copy_copy", (c_ptr,), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_frozendict_snapshot = extern("py_frozendict_snapshot", (c_ptr, c_ptr), c_ptr)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)

py_set_len = extern("py_set_len", (c_ptr,), c_int64)
py_set_pop = extern("py_set_pop", (c_ptr,), c_ptr)
py_set_new = extern("py_set_new", (), c_ptr)
py_set_from_iterable = extern("py_set_from_iterable", (c_ptr,), c_ptr)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_frozenset_new = extern("py_frozenset_new", (), c_ptr)
py_frozenset_from_iterable = extern("py_frozenset_from_iterable", (c_ptr,), c_ptr)
py_set_update = extern("py_set_update", (c_ptr, c_ptr), c_void)
py_set_intersection = extern("py_set_intersection", (c_ptr, c_ptr), c_ptr)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_set_remove = extern("py_set_remove", (c_ptr, c_ptr), c_int64)
py_set_clear = extern("py_set_clear", (c_ptr,), c_void)
py_set_contains = extern("py_set_contains", (c_ptr, c_ptr), c_int64)
py_set_issubset = extern("py_set_issubset", (c_ptr, c_ptr), c_int64)
py_set_issuperset = extern("py_set_issuperset", (c_ptr, c_ptr), c_int64)
py_set_isdisjoint = extern("py_set_isdisjoint", (c_ptr, c_ptr), c_int64)
py_set_call_method_slots = extern(
    "py_set_call_method_slots", (c_ptr, c_int64, c_ptr, c_ptr, c_ptr), c_int64
)
py_set_difference = extern("py_set_difference", (c_ptr, c_ptr), c_ptr)
py_threading_lock_acquire = extern(
    "py_threading_lock_acquire", (c_ptr,), c_int64
)
py_threading_lock_release = extern(
    "py_threading_lock_release", (c_ptr,), c_int64
)
py_threading_rlock_acquire = extern(
    "py_threading_rlock_acquire", (c_ptr,), c_int64
)
py_threading_rlock_release = extern(
    "py_threading_rlock_release", (c_ptr,), c_int64
)
py_threading_class_of = extern("py_threading_class_of", (c_ptr,), c_ptr)
py_threading_member = extern("py_threading_member", (c_ptr, c_ptr), c_ptr)
pcc_class_bind_member = extern("pcc_class_bind_member", (c_ptr, c_ptr, c_ptr), c_ptr)
py_threading_lock_locked = extern(
    "py_threading_lock_locked", (c_ptr,), c_int64
)
py_threading_semaphore_acquire = extern("py_threading_semaphore_acquire", (c_ptr,), c_int64)
py_threading_semaphore_release = extern("py_threading_semaphore_release", (c_ptr,), c_int64)
py_threading_event_set = extern("py_threading_event_set", (c_ptr,), c_int64)
py_threading_event_clear = extern("py_threading_event_clear", (c_ptr,), c_int64)
py_threading_event_is_set = extern("py_threading_event_is_set", (c_ptr,), c_int64)
py_threading_event_wait = extern("py_threading_event_wait", (c_ptr,), c_int64)
py_threading_condition_acquire = extern("py_threading_condition_acquire", (c_ptr,), c_int64)
py_threading_condition_acquire_args = extern("py_threading_condition_acquire_args", (c_ptr, c_ptr, c_ptr), c_int64)
py_threading_condition_release = extern("py_threading_condition_release", (c_ptr,), c_int64)
py_threading_condition_locked = extern("py_threading_condition_locked", (c_ptr,), c_int64)
py_threading_condition_wait_for = extern("py_threading_condition_wait_for", (c_ptr, c_ptr, c_ptr), c_ptr)
py_threading_condition_wait = extern("py_threading_condition_wait", (c_ptr,), c_int64)
py_threading_condition_wait_timeout = extern("py_threading_condition_wait_timeout", (c_ptr, c_ptr), c_int64)
py_threading_condition_notify_args = extern("py_threading_condition_notify_args", (c_ptr, c_ptr), c_int64)
py_threading_condition_notify_all = extern("py_threading_condition_notify_all", (c_ptr,), c_int64)
py_threading_lock_acquire_args = extern(
    "py_threading_lock_acquire_args", (c_ptr, c_ptr, c_ptr), c_int64
)
py_threading_semaphore_acquire_args = extern(
    "py_threading_semaphore_acquire_args", (c_ptr, c_ptr, c_ptr), c_int64
)
py_threading_semaphore_release_args = extern(
    "py_threading_semaphore_release_args", (c_ptr, c_ptr), c_int64
)
py_threading_thread_start = extern("py_threading_thread_start", (c_ptr,), c_int64)
py_threading_thread_join_args = extern("py_threading_thread_join_args", (c_ptr, c_ptr), c_int64)
py_threading_thread_is_alive = extern("py_threading_thread_is_alive", (c_ptr,), c_int64)
py_threading_event_wait_args = extern(
    "py_threading_event_wait_args", (c_ptr, c_ptr), c_int64
)
py_set_symmetric_difference = extern(
    "py_set_symmetric_difference", (c_ptr, c_ptr), c_ptr
)

py_class_new_builtin = extern("py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_new_from_objects = extern("py_class_new_from_objects", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_subs_object_root = extern("py_subs_object_root", (), c_ptr)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
py_class_new_override = extern("py_class_new_override", (c_ptr,), c_ptr)
py_class_init_is_assigned = extern("py_class_init_is_assigned", (c_ptr,), c_int64)
py_class_assigned_init = extern("py_class_assigned_init", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_container_subclass_storage = extern("py_container_subclass_storage", (c_ptr, c_int64), c_ptr)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_class_getattr = extern("py_class_getattr", (c_ptr, c_ptr), c_ptr)
py_class_metaclass_call = extern("py_class_metaclass_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_class_setattr = extern("py_class_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_class_delattr = extern("py_class_delattr", (c_ptr, c_ptr), c_int64)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_tuple_type_new = extern("py_tuple_type_new", (), c_ptr)
py_tuple_getattr = extern("py_tuple_getattr", (c_ptr, c_ptr), c_ptr)
py_class_is_tuple_subclass = extern("py_class_is_tuple_subclass", (c_ptr,), c_int64)
py_tuple_class_call = extern("py_tuple_class_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_class_is_str_subclass = extern("py_class_is_str_subclass", (c_ptr,), c_int64)
py_class_takes_no_arguments = extern("py_class_takes_no_arguments", (c_ptr,), c_int64)
py_class_method_for_call = extern("py_class_method_for_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_frozenset_subclass_new = extern("py_frozenset_subclass_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_subclass_new = extern("py_str_subclass_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_instance_getattr = extern("py_instance_getattr", (c_ptr, c_ptr), c_ptr)
py_instance_getattr_for_call = extern("py_instance_getattr_for_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_instance_getattr_default = extern(
    "py_instance_getattr_default", (c_ptr, c_ptr), c_ptr
)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_instance_delattr = extern("py_instance_delattr", (c_ptr, c_ptr), c_int64)
py_module_object_stream = extern("py_module_object_stream", (c_ptr, c_ptr), c_int64)
py_sys_stream_set = extern("py_sys_stream_set", (c_int64, c_ptr), c_void)
py_type_refuse_object_store = extern("py_type_refuse_object_store", (c_ptr, c_ptr), c_int64)
py_obj_run_store_hook = extern(
    "py_obj_run_store_hook", (c_ptr, c_ptr, c_ptr, c_int64), c_int64
)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)
py_iter_adapter_call = extern("py_iter_adapter_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_traceback_object = extern("py_exc_traceback_object", (c_ptr,), c_ptr)
py_exc_clear_traceback = extern("py_exc_clear_traceback", (c_ptr,), c_void)
py_exc_set_traceback = extern("py_exc_set_traceback", (c_ptr, c_ptr), c_int64)
py_exc_get_args = extern("py_exc_get_args", (c_ptr,), c_ptr)
py_exc_get_legacy_value = extern("py_exc_get_legacy_value", (c_ptr,), c_ptr)
py_file_getattr = extern("py_file_getattr", (c_ptr, c_ptr), c_ptr)
py_file_store = extern("py_file_store", (c_ptr, c_ptr, c_ptr), c_int64)
py_unicode_decode_error_new = extern("py_unicode_decode_error_new", (c_ptr,), c_ptr)
py_unicode_encode_error_new = extern("py_unicode_encode_error_new", (c_ptr,), c_ptr)
py_unicode_error_get_field = extern("py_unicode_error_get_field", (c_ptr, c_int64), c_ptr)
py_unicode_error_set_field = extern("py_unicode_error_set_field", (c_ptr, c_int64, c_ptr), c_int64)
py_os_error_get_field = extern("py_os_error_get_field", (c_ptr, c_int64), c_ptr)
py_os_error_set_field = extern("py_os_error_set_field", (c_ptr, c_int64, c_ptr), c_int64)
py_os_error_member = extern("py_os_error_member", (c_ptr,), c_int64)
py_os_error_init = extern("py_os_error_init", (c_ptr, c_ptr), c_int64)
py_class_exception_override = extern("py_class_exception_override", (c_ptr, c_ptr), c_int64)
py_os_error_new = extern("py_os_error_new", (c_int64, c_ptr), c_ptr)
py_exc_new_with_class = extern("py_exc_new_with_class", (c_ptr, c_ptr), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_file_type_kind = extern("py_file_type_kind", (c_ptr,), c_int64)
py_func_definition = extern("py_func_definition", (c_ptr,), c_ptr)
pcc_dict_get_name_bytes = extern("pcc_dict_get_name_bytes", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_view_class_kind = extern("py_dict_view_class_kind", (c_ptr,), c_int64)
py_dict_view_kind = extern("py_dict_view_kind", (c_ptr,), c_int64)
py_range_bool = extern("py_range_bool", (c_ptr,), c_int64)
py_range_getitem = extern("py_range_getitem", (c_ptr, c_ptr), c_ptr)
py_range_is = extern("py_range_is", (c_ptr,), c_int64)
py_range_len = extern("py_range_len", (c_ptr,), c_int64)
py_dict_view_len = extern("py_dict_view_len", (c_ptr,), c_int64)
py_dict_view_new = extern("py_dict_view_new", (c_ptr, c_int64), c_ptr)
py_user_len_dispatch = extern("py_user_len_dispatch", (c_ptr, c_ptr), c_int64)
py_user_truth = extern("py_user_truth", (c_ptr,), c_int64)
py_user_getitem_dispatch = extern("py_user_getitem_dispatch", (c_ptr, c_ptr), c_ptr)
py_user_setitem_dispatch = extern(
    "py_user_setitem_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_user_delitem_dispatch = extern(
    "py_user_delitem_dispatch", (c_ptr, c_ptr, c_ptr), c_int64
)
py_func_call = extern("py_func_call", (c_ptr, c_ptr), c_ptr)
py_func_try_vector_call_keywords = extern(
    "py_func_try_vector_call_keywords", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_func_call_kwargs = extern("py_func_call_kwargs", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_method_kwargs = extern("py_obj_call_method_kwargs", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_super_type_init = extern("py_super_type_init", (c_ptr,), c_void)
py_func_get_code_metadata = extern("py_func_get_code_metadata", (c_ptr,), c_ptr)
py_func_get_defaults_metadata = extern(
    "py_func_get_defaults_metadata", (c_ptr,), c_ptr
)
py_func_get_kwdefaults_metadata = extern(
    "py_func_get_kwdefaults_metadata", (c_ptr,), c_ptr
)
py_func_text_signature = extern("py_func_text_signature", (c_ptr,), c_ptr)
pcc_capi_function_text = extern("pcc_capi_function_text", (c_ptr, c_int64), c_ptr)
pcc_class_answers_dunder_class = extern("pcc_class_answers_dunder_class", (c_ptr,), c_int64)
py_weakref_call_object = extern("py_weakref_call_object", (c_ptr, c_ptr, c_ptr), c_ptr)
py_weakref_getattr = extern("py_weakref_getattr", (c_ptr, c_ptr), c_ptr)
py_weakref_type = extern("py_weakref_type", (), c_ptr)
py_weakref_type_call = extern("py_weakref_type_call", (c_ptr, c_ptr), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_call_cext_object = extern(
    "pcc_capi_call_cext_object", (c_ptr, c_ptr, c_ptr), c_ptr
)
pcc_capi_cext_ternary_power = extern(
    "pcc_capi_cext_ternary_power", (c_ptr, c_ptr, c_ptr), c_ptr
)
pcc_capi_cext_binary_number = extern(
    "pcc_capi_cext_binary_number", (c_ptr, c_ptr, c_int64), c_ptr
)
pcc_capi_cext_truthy = extern("pcc_capi_cext_truthy", (c_ptr,), c_int64)
pcc_capi_cext_object_getattr = extern(
    "pcc_capi_cext_object_getattr", (c_ptr, c_ptr), c_ptr
)
PyObject_GenericSetAttr = extern("PyObject_GenericSetAttr", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_cext_object_setattr = extern(
    "pcc_capi_cext_object_setattr", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_class_super_raise_message = extern("pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
pcc_capi_cext_object_getitem = extern(
    "pcc_capi_cext_object_getitem", (c_ptr, c_ptr), c_ptr
)
pcc_capi_cext_object_setitem = extern(
    "pcc_capi_cext_object_setitem", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_capi_cext_object_length = extern(
    "pcc_capi_cext_object_length", (c_ptr,), c_int64
)
pcc_capi_type_object_is_callable = extern(
    "pcc_capi_type_object_is_callable", (c_ptr,), c_int64
)
pcc_capi_is_type_object_value = extern(
    "pcc_capi_is_type_object_value", (c_ptr,), c_int64
)
pcc_capi_type_object_issubclass = extern(
    "pcc_capi_type_object_issubclass", (c_ptr, c_ptr), c_int64
)
pcc_capi_type_object_getattr = extern(
    "pcc_capi_type_object_getattr", (c_ptr, c_ptr), c_ptr
)
pcc_capi_type_object_setattr = extern(
    "pcc_capi_type_object_setattr", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_capi_type_native_base_issubclass = extern(
    "pcc_capi_type_native_base_issubclass", (c_ptr, c_ptr), c_int64
)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_type_has_class = extern("pcc_capi_type_has_class", (c_ptr,), c_int64)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
pcc_capi_builtin_type_token = extern("pcc_capi_builtin_type_token", (c_ptr,), c_ptr)
pcc_capi_builtin_object_getattr = extern(
    "pcc_capi_builtin_object_getattr", (c_ptr, c_ptr), c_ptr
)
pcc_capi_call_type_object = extern(
    "pcc_capi_call_type_object", (c_ptr, c_ptr, c_ptr), c_ptr
)
py_int_truediv = extern("py_int_truediv", (c_ptr, c_ptr), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_is_exactly = extern("py_exc_is_exactly", (c_ptr, c_ptr), c_int64)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_exc_state_ensure_slot = extern("py_exc_state_ensure_slot", (c_ptr,), c_int64)
py_exc_set_cause = extern("py_exc_set_cause", (c_ptr, c_ptr), c_void)
py_exc_set_args = extern("py_exc_set_args", (c_ptr, c_ptr), c_int64)
py_exc_dict = extern("py_exc_dict", (c_ptr, c_int64), c_ptr)
py_exc_replace_dict = extern("py_exc_replace_dict", (c_ptr, c_ptr), c_void)
py_exc_members = extern("py_exc_members", (c_ptr, c_int64), c_ptr)
py_exc_has_member = extern("py_exc_has_member", (c_ptr, c_ptr), c_int64)
py_exc_member_family = extern("py_exc_member_family", (c_ptr,), c_int64)
py_syntax_error_argument = extern("py_syntax_error_argument", (c_ptr, c_ptr), c_ptr)
py_exc_set_context = extern("py_exc_set_context", (c_ptr, c_ptr), c_void)
py_exc_is_traceback = extern("py_exc_is_traceback", (c_ptr,), c_int64)
py_func_kind = extern("py_func_kind", (c_ptr,), c_int64)
py_builtin_callable = extern("py_builtin_callable", (c_ptr,), c_ptr)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_cached_name_key = extern("pcc_cached_name_key", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_func_definition_name = extern("py_func_definition_name", (c_ptr, c_ptr), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_str_ord = extern("py_str_ord", (c_ptr,), c_int64)
py_str_ord_at_i64 = extern("py_str_ord_at_i64", (c_ptr, c_int64), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_gen_send = extern("py_gen_send", (c_ptr, c_ptr), c_ptr)
py_gen_line = extern("py_gen_line", (c_ptr,), c_int64)
py_gen_code = extern("py_gen_code", (c_ptr,), c_ptr)
py_gen_delegate = extern("py_gen_delegate", (c_ptr,), c_ptr)
py_gen_qualname = extern("py_gen_qualname", (c_ptr,), c_ptr)
py_gen_state = extern("py_gen_state", (c_ptr,), c_int64)
py_code_of = extern("py_code_of", (c_ptr,), c_ptr)
py_coroutine_body = extern("py_coroutine_body", (c_ptr,), c_ptr)
py_frame_suspended = extern("py_frame_suspended", (c_ptr, c_int64, c_ptr), c_ptr)
py_frame_running = extern("py_frame_running", (c_ptr,), c_ptr)
py_func_set_code = extern("py_func_set_code", (c_ptr, c_ptr), c_int64)
py_func_closure = extern("py_func_closure", (c_ptr,), c_ptr)
py_func_globals = extern("py_func_globals", (c_ptr,), c_ptr)
py_class_metaclass = extern("py_class_metaclass", (c_ptr,), c_ptr)
py_descriptor_protocol_method = extern("py_descriptor_protocol_method", (c_ptr, c_ptr), c_ptr)
py_function_call_member = extern("py_function_call_member", (), c_ptr)
py_member_owner_class = extern("py_member_owner_class", (c_ptr,), c_ptr)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_annotations_missing = extern("py_annotations_missing", (c_ptr, c_ptr), c_ptr)
py_annotations_name = extern("py_annotations_name", (c_ptr,), c_int64)
py_annotations_store = extern("py_annotations_store", (c_ptr, c_ptr, c_ptr, c_int64), c_int64)
py_iter_class_add_members = extern("py_iter_class_add_members", (c_ptr, c_int64), c_int64)
py_iter_class_add_hint = extern("py_iter_class_add_hint", (c_ptr,), c_int64)
py_iter_adapter_type = extern("py_iter_adapter_type", (c_int64,), c_ptr)
pcc_class_member_decimal = extern("pcc_class_member_decimal", (c_ptr, c_int64), c_ptr)
pcc_descriptor_subclass_new = extern("pcc_descriptor_subclass_new", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_class_owns_function = extern("pcc_class_owns_function", (c_ptr, c_ptr), c_int64)
py_value_is_abstract = extern("py_value_is_abstract", (c_ptr,), c_int64)
py_native_member_owner = extern("py_native_member_owner", (c_ptr,), c_ptr)
pcc_builtin_doc = extern("pcc_builtin_doc", (c_ptr, c_ptr, c_int64), c_ptr)
py_class_derives_type = extern("py_class_derives_type", (c_ptr,), c_int64)
py_type_new_from_objects = extern("py_type_new_from_objects", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_user_ternary_dispatch = extern(
    "py_user_ternary_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_user_special_dispatch = extern(
    "py_user_special_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr
)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)
py_inherited_sequence = extern("py_inherited_sequence", (c_ptr, c_ptr, c_ptr), c_ptr)
py_inherited_operands = extern("py_inherited_operands", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_user_binop_dispatch = extern(
    "py_user_binop_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_obj_special_present = extern("py_obj_special_present", (c_ptr, c_ptr), c_int64)
py_int_add = extern("py_int_add", (c_ptr, c_ptr), c_ptr)
py_int_sub = extern("py_int_sub", (c_ptr, c_ptr), c_ptr)
py_int_mul = extern("py_int_mul", (c_ptr, c_ptr), c_ptr)
py_int_and = extern("py_int_and", (c_ptr, c_ptr), c_ptr)
py_int_or = extern("py_int_or", (c_ptr, c_ptr), c_ptr)
py_int_xor = extern("py_int_xor", (c_ptr, c_ptr), c_ptr)
py_int_shl = extern("py_int_shl", (c_ptr, c_ptr), c_ptr)
py_int_shr = extern("py_int_shr", (c_ptr, c_ptr), c_ptr)
py_float_add = extern("py_float_add", (c_ptr, c_ptr), c_ptr)
py_float_sub = extern("py_float_sub", (c_ptr, c_ptr), c_ptr)
py_float_mul = extern("py_float_mul", (c_ptr, c_ptr), c_ptr)
py_complex_add = extern("py_complex_add", (c_ptr, c_ptr), c_ptr)
py_complex_sub = extern("py_complex_sub", (c_ptr, c_ptr), c_ptr)
py_complex_pow = extern("py_complex_pow", (c_ptr, c_ptr), c_ptr)
py_float_pow = extern("py_float_pow", (c_ptr, c_ptr), c_ptr)
py_int_pow = extern("py_int_pow", (c_ptr, c_ptr), c_ptr)
py_int_pow_mod = extern("py_int_pow_mod", (c_ptr, c_ptr, c_ptr), c_ptr)
py_complex_mul = extern("py_complex_mul", (c_ptr, c_ptr), c_ptr)
py_complex_div = extern("py_complex_div", (c_ptr, c_ptr), c_ptr)
py_str_repeat = extern("py_str_repeat", (c_ptr, c_ptr), c_ptr)
py_list_repeat = extern("py_list_repeat", (c_ptr, c_ptr), c_ptr)
py_tuple_repeat = extern("py_tuple_repeat", (c_ptr, c_ptr), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_value_of = extern("py_float_value_of", (c_ptr,), c_double)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_int_from_cstr_or_raise = extern("py_int_from_cstr_or_raise", (c_ptr, c_int32), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_concat_error = extern("py_str_concat_error", (c_ptr,), c_ptr)
py_builtin_method_for_call = extern("py_builtin_method_for_call", (c_ptr, c_ptr), c_ptr)
py_coroutine_class = extern("py_coroutine_class", (), c_ptr)
py_obj_next = extern("py_obj_next", (c_ptr,), c_ptr)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_coroutine_bound_method = extern("py_coroutine_bound_method", (c_ptr, c_int64), c_ptr)
py_continuation_class = extern("py_continuation_class", (), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_bytes_getitem = extern("py_bytes_getitem", (c_ptr, c_ptr), c_ptr)
py_bytes_concat = extern("py_bytes_concat", (c_ptr, c_ptr), c_ptr)
py_bytes_concat_like = extern("py_bytes_concat_like", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytearray_setitem = extern("py_bytearray_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_bytearray_del_slice = extern(
    "py_bytearray_del_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_obj_call_sync = extern("py_obj_call_sync", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_vector_borrowed_roots = extern(
    "py_obj_call_vector_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64
)
py_obj_call_default_sync = extern("py_obj_call_default_sync", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_context_is_deferred = extern("py_obj_call_context_is_deferred", (), c_int64)


py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_load_borrowed_ptr = extern("pcc_gc_load_borrowed_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_retain = extern("pcc_gc_retain", (c_ptr,), c_ptr)
pcc_gc_release = extern("pcc_gc_release", (c_ptr,), c_void)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_diagnostics_runtime_log_event_code = extern(
    "pcc_diagnostics_runtime_log_event_code",
    (c_int32, c_int32, c_int64, c_int64, c_ptr),
    c_void,
)


define_global_ptr_null("pcc_type_cls_none")
# types.GenericAlias, the | of types and the union class (pcc/stdlib/_pcc_type_alias.py).
define_global_ptr_null("pcc_type_alias_ctor")
define_global_ptr_null("pcc_type_union_ctor")
define_global_ptr_null("pcc_type_union_class")
define_global_ptr_null("pcc_type_cls_ellipsis")
define_global_ptr_null("pcc_type_cls_notimplemented")
define_global_ptr_null("pcc_type_cls_function")
define_global_ptr_null("pcc_type_cls_builtin_function")
define_global_ptr_null("pcc_type_cls_method")
define_global_ptr_null("pcc_type_cls_wrapper_descriptor")
define_global_ptr_null("pcc_type_cls_method_wrapper")
define_global_ptr_null("pcc_type_cls_method_descriptor")
define_global_ptr_null("pcc_type_cls_bool")
define_global_ptr_null("pcc_type_cls_int")
define_global_ptr_null("pcc_type_cls_float")
define_global_ptr_null("pcc_type_cls_str")
define_global_ptr_null("pcc_type_cls_list")
define_global_ptr_null("pcc_type_cls_dict")
define_global_ptr_null("pcc_type_cls_tuple")
define_global_ptr_null("pcc_type_cls_set")
define_global_ptr_null("pcc_type_cls_frozenset")
define_global_ptr_null("pcc_type_cls_type")
define_global_ptr_null("pcc_type_cls_complex")
define_global_ptr_null("pcc_type_cls_bytes")
define_global_ptr_null("pcc_type_cls_bytearray")
define_global_ptr_null("pcc_type_cls_memoryview")
# The classes of iterator and generator objects, by _iter_kind.
define_global_null_ptr_array("pcc_type_cls_iterators", 16)
define_global_ptr_null("pcc_type_cls_staticmethod")
define_global_ptr_null("pcc_type_cls_classmethod")
define_global_ptr_null("pcc_type_cls_property")
define_global_ptr_null("pcc_type_cls_object")
define_global_ptr_null("pcc_type_cls_super")
define_global_ptr_null("pcc_slice_cls")


define_global_struct_words(
    "pcc_builtin_type_root_slots",
    "pcc_type_cls_none",
    "pcc_type_cls_ellipsis",
    "pcc_type_cls_notimplemented",
    "pcc_type_cls_function",
    "pcc_type_cls_builtin_function",
    "pcc_type_cls_method",
    "pcc_type_cls_wrapper_descriptor",
    "pcc_type_cls_method_wrapper",
    "pcc_type_cls_method_descriptor",
    "pcc_type_cls_bool",
    "pcc_type_cls_int",
    "pcc_type_cls_float",
    "pcc_type_cls_str",
    "pcc_type_cls_list",
    "pcc_type_cls_dict",
    "pcc_type_cls_tuple",
    "pcc_type_cls_set",
    "pcc_type_cls_frozenset",
    "pcc_type_cls_type",
    "pcc_type_cls_complex",
    "pcc_type_cls_bytes",
    "pcc_type_cls_bytearray",
    "pcc_type_cls_memoryview",
    "pcc_type_cls_staticmethod",
    "pcc_type_cls_classmethod",
    "pcc_type_cls_property",
    "pcc_type_cls_object",
    "pcc_type_cls_super",
    "pcc_slice_cls",
    0,
)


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
    return (load_i8(s, 0) == 95 and load_i8(s, 1) == 95
            and load_i8(s, 2) == 100 and load_i8(s, 3) == 105
            and load_i8(s, 4) == 99 and load_i8(s, 5) == 116
            and load_i8(s, 6) == 95 and load_i8(s, 7) == 95
            and load_i8(s, 8) == 0)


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


def _cstr_is_dunder_qualname(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 12:
        return 0
    if load_i8(s, 2) != 113:
        return 0
    if load_i8(s, 3) != 117:
        return 0
    if load_i8(s, 4) != 97:
        return 0
    if load_i8(s, 5) != 108:
        return 0
    if load_i8(s, 6) != 110:
        return 0
    if load_i8(s, 7) != 97:
        return 0
    if load_i8(s, 8) != 109:
        return 0
    if load_i8(s, 9) != 101:
        return 0
    if load_i8(s, 10) != 95:
        return 0
    if load_i8(s, 11) != 95:
        return 0
    return 1


def _cstr_is_dunder_doc(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 7:
        return 0
    if load_i8(s, 2) != 100:
        return 0
    if load_i8(s, 3) != 111:
        return 0
    if load_i8(s, 4) != 99:
        return 0
    if load_i8(s, 5) != 95:
        return 0
    if load_i8(s, 6) != 95:
        return 0
    return 1


def _cstr_is_dunder_code(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 8:
        return 0
    if load_i8(s, 2) != 99:
        return 0
    if load_i8(s, 3) != 111:
        return 0
    if load_i8(s, 4) != 100:
        return 0
    if load_i8(s, 5) != 101:
        return 0
    if load_i8(s, 6) != 95:
        return 0
    if load_i8(s, 7) != 95:
        return 0
    return 1


def _cstr_is_dunder_defaults(s) -> int:
    if strlen(s) != 12:
        return 0
    if load_i8(s, 0) != 95 or load_i8(s, 1) != 95:
        return 0
    if load_i8(s, 2) != 100 or load_i8(s, 3) != 101:
        return 0
    if load_i8(s, 4) != 102 or load_i8(s, 5) != 97:
        return 0
    if load_i8(s, 6) != 117 or load_i8(s, 7) != 108:
        return 0
    if load_i8(s, 8) != 116 or load_i8(s, 9) != 115:
        return 0
    if load_i8(s, 10) != 95 or load_i8(s, 11) != 95:
        return 0
    return 1


def _cstr_is_dunder_self(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 8:
        return 0
    if load_i8(s, 2) != 115:
        return 0
    if load_i8(s, 3) != 101:
        return 0
    if load_i8(s, 4) != 108:
        return 0
    if load_i8(s, 5) != 102:
        return 0
    if load_i8(s, 6) != 95:
        return 0
    if load_i8(s, 7) != 95:
        return 0
    return 1


def _cstr_is_dunder_cause(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 9:
        return 0
    if load_i8(s, 2) != 99:
        return 0
    if load_i8(s, 3) != 97:
        return 0
    if load_i8(s, 4) != 117:
        return 0
    if load_i8(s, 5) != 115:
        return 0
    if load_i8(s, 6) != 101:
        return 0
    if load_i8(s, 7) != 95:
        return 0
    if load_i8(s, 8) != 95:
        return 0
    return 1


def _cstr_is_dunder_context(s) -> int:
    if load_i8(s, 0) != 95:
        return 0
    if load_i8(s, 1) != 95:
        return 0
    if strlen(s) != 11:
        return 0
    if load_i8(s, 2) != 99:
        return 0
    if load_i8(s, 3) != 111:
        return 0
    if load_i8(s, 4) != 110:
        return 0
    if load_i8(s, 5) != 116:
        return 0
    if load_i8(s, 6) != 101:
        return 0
    if load_i8(s, 7) != 120:
        return 0
    if load_i8(s, 8) != 116:
        return 0
    if load_i8(s, 9) != 95:
        return 0
    if load_i8(s, 10) != 95:
        return 0
    return 1


def _cstr_is_value(s) -> int:
    if strlen(s) != 5:
        return 0
    if load_i8(s, 0) != 118:
        return 0
    if load_i8(s, 1) != 97:
        return 0
    if load_i8(s, 2) != 108:
        return 0
    if load_i8(s, 3) != 117:
        return 0
    if load_i8(s, 4) != 101:
        return 0
    return 1


def _cstr_is_msg(s) -> int:
    if strlen(s) != 3:
        return 0
    if load_i8(s, 0) != 109:
        return 0
    if load_i8(s, 1) != 115:
        return 0
    if load_i8(s, 2) != 103:
        return 0
    return 1


def _cstr_is_args(s) -> int:
    if strlen(s) != 4:
        return 0
    if load_i8(s, 0) != 97:  # 'a'
        return 0
    if load_i8(s, 1) != 114:  # 'r'
        return 0
    if load_i8(s, 2) != 103:  # 'g'
        return 0
    if load_i8(s, 3) != 115:  # 's'
        return 0
    return 1


def _cstr_is_send(s) -> int:
    if strlen(s) != 4:
        return 0
    if load_i8(s, 0) != 115:
        return 0
    if load_i8(s, 1) != 101:
        return 0
    if load_i8(s, 2) != 110:
        return 0
    if load_i8(s, 3) != 100:
        return 0
    return 1


def _cstr_is_pop(s) -> int:
    if strlen(s) != 3:
        return 0
    if load_i8(s, 0) != 112:
        return 0
    if load_i8(s, 1) != 111:
        return 0
    if load_i8(s, 2) != 112:
        return 0
    return 1


def _type_of(o) -> int:
    if is_tagged_int(o) != 0:
        return PY_TYPE_INT  # PY_TYPE_INT
    return load_i32(o, 8)


def _complex_numeric_pair(at: int, bt: int) -> int:
    """A complex operand against int, bool, float or complex.

    Only these pairs promote to complex; ``complex - str`` and friends must
    still reach the protocol and its TypeError.
    """
    if at != PY_TYPE_COMPLEX and bt != PY_TYPE_COMPLEX:
        return 0
    if at != PY_TYPE_INT and at != PY_TYPE_BOOL and at != PY_TYPE_FLOAT and at != PY_TYPE_COMPLEX:
        return 0
    if bt != PY_TYPE_INT and bt != PY_TYPE_BOOL and bt != PY_TYPE_FLOAT and bt != PY_TYPE_COMPLEX:
        return 0
    return 1


@c_abi_export("py_obj_truthy")
def py_obj_truthy(o) -> int:
    if ptr_is_null(o) != 0:
        return 0
    if ptr_eq(o, global_load_ptr("py_None")) != 0:
        return 0
    if ptr_eq(o, global_load_ptr("py_False")) != 0:
        return 0
    if ptr_eq(o, global_load_ptr("py_True")) != 0:
        return 1
    if ptr_eq(o, global_load_ptr("py_NotImplemented")) != 0:
        # Python 3.14+: NotImplementedType.__bool__ raises.
        py_raise_owned(py_exc_new(3, cstr("NotImplemented should not be used in a boolean context")))
        return 0
    if is_tagged_int(o) != 0:
        if py_int_value_i64(o) != 0:
            return 1
        return 0
    tag: int = load_i32(o, 8)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        cext_truth: int = pcc_capi_cext_truthy(o)
        if cext_truth > 0:
            return 1
        return 0
    if tag == PY_TYPE_INT:  # PY_TYPE_INT
        if py_int_value_i64(o) != 0:
            return 1
        return 0
    if tag == PY_TYPE_FLOAT:  # PY_TYPE_FLOAT — read i64 bits at offset 16
        # Only the two signed-zero encodings have zero magnitude bits.
        if (load_i64(o, 16) & 0x7fffffffffffffff) != 0:
            return 1
        return 0
    if tag == PY_TYPE_COMPLEX:  # real bits at 16, imaginary bits at 24
        if ((load_i64(o, 16) | load_i64(o, 24)) & 0x7fffffffffffffff) != 0:
            return 1
        return 0
    if tag == PY_TYPE_LIST:  # PY_TYPE_LIST — length@16
        if load_i64(o, 16) != 0:
            return 1
        return 0
    if tag == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE — len@16
        if load_i64(o, 16) != 0:
            return 1
        return 0
    if tag == PY_TYPE_STR:  # PY_TYPE_STR — byte_len@16
        if load_i64(o, 16) != 0:
            return 1
        return 0
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        if py_bytes_len(o) != 0:
            return 1
        return 0
    if tag == PY_TYPE_MEMORYVIEW:
        if py_memoryview_len(o) != 0:
            return 1
        return 0
    if tag == PY_TYPE_DICT:  # PY_TYPE_DICT — size@16
        if load_i64(o, 16) != 0:
            return 1
        return 0
    if tag == PY_TYPE_SET:  # public leaf reads the atomically published size
        if py_set_len(o) != 0:
            return 1
        return 0
    # A class's truth is its metaclass's __bool__/__len__: the special lookup
    # on a class object resolves its metaclass, as CPython's type slots do.
    if _is_instance_tag(tag) != 0 or tag == PY_TYPE_CLASS:
        if py_range_is(o) != 0:
            return 1 if py_range_bool(o) > 0 else 0
        return py_user_truth(o)
    return 1


@c_abi_export("py_obj_truthy_rooted")
def py_obj_truthy_rooted(slot) -> int:
    """Truth of the object in one of the caller frame's own root slots.

    Nothing else rebinds that slot during the call, so it keeps the object
    alive and the caller needs no retain or lease of its own. A value
    whose truth is a header or field read is decided here without a call.
    Every other value may run __bool__ or __len__ (and reach a safepoint),
    so it is retained around py_obj_truthy exactly as the caller did before.
    """
    o = pcc_gc_load_borrowed_ptr(null(), slot)
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return py_obj_truthy(o)
    # Static singletons never move; NotImplemented raises in py_obj_truthy.
    if (ptr_eq(o, global_load_ptr("py_None")) != 0
            or ptr_eq(o, global_load_ptr("py_False")) != 0
            or ptr_eq(o, global_load_ptr("py_True")) != 0
            or ptr_eq(o, global_load_ptr("py_NotImplemented")) != 0):
        return py_obj_truthy(o)
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_FLOAT:
        if (load_i64(o, 16) & 0x7fffffffffffffff) != 0:
            return 1
        return 0
    if (tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_STR
            or tag == PY_TYPE_DICT):
        if load_i64(o, 16) != 0:
            return 1
        return 0
    if tag == PY_TYPE_SET:
        return 1 if py_set_len(o) != 0 else 0
    held = pcc_gc_retain(o)
    truth: int = py_obj_truthy(held)
    pcc_gc_release(held)
    return truth


@c_abi_export("py_obj_type_tag")
def py_obj_type_tag(o) -> int:
    if ptr_is_null(o) != 0:
        return -1
    return _type_of(o)


def _has_class_operators(tag: int) -> int:
    """Whether a class may define the operators of an object with this tag: an
    instance, or a class, for which its metaclass defines them."""
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START or tag == PY_TYPE_CLASS:
        return 1
    return 0


def _plain_float_pair(a, b) -> int:
    """Whether ``a`` and ``b`` are an exact float each, or one of them and a
    small int. No class can change what an operator does with such a pair."""
    if is_tagged_int(a) != 0:
        return 1 if is_tagged_int(b) == 0 and load_i32(b, 8) == PY_TYPE_FLOAT else 0
    if load_i32(a, 8) != PY_TYPE_FLOAT:
        return 0
    return 1 if is_tagged_int(b) != 0 or load_i32(b, 8) == PY_TYPE_FLOAT else 0


def _plain_float_value(value) -> float:
    if is_tagged_int(value) != 0:
        small: int = untag_int(value)
        return float(small)
    return load_f64(value, 16)


@c_abi_export("py_obj_add")
def py_obj_add(a, b):
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for +")))
        return null()
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if at == bt:
        # Two of the same builtin sequence are what most calls join. No case
        # below stands before theirs: pcc/proof/add_order.py.
        if at == PY_TYPE_STR:
            return py_str_concat(a, b)
        if at == PY_TYPE_LIST:
            return py_list_concat(a, b)
        if at == PY_TYPE_TUPLE:
            return py_tuple_concat(a, b)
    if _plain_float_pair(a, b) != 0:
        return py_float_from_f64(_plain_float_value(a) + _plain_float_value(b))
    # C-extension slots take precedence over builtin numeric fast paths for
    # mixed operands (for example ndarray + native float).
    if (
        pcc_capi_is_cext_type_tag(at) != 0
        or pcc_capi_is_cext_type_tag(bt) != 0
    ):
        return pcc_capi_cext_binary_number(a, b, 0)
    # A builtin numeric operand must not consume a user instance before
    # its forward/reflected protocol gets a chance to answer. The
    # numeric helpers below only implement builtin numeric pairs.
    if (at == PY_TYPE_LIST and (bt == PY_TYPE_INSTANCE or bt >= PY_TYPE_USER_CLASS_START)
            and pcc_capi_is_cext_type_tag(bt) == 0):
        # list.__add__ takes a list subclass instance, unless its class
        # answers the reflected operator itself.
        right_cls = pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(right_cls) == 0 and ptr_is_null(py_class_lookup(right_cls, cstr("__radd__"))) != 0:
            right_items = py_container_subclass_storage(b, PY_TYPE_LIST)
            if ptr_is_null(right_items) == 0:
                return py_list_concat(a, right_items)
            if py_err_occurred() != 0:
                return null()
    if (at == PY_TYPE_STR and (bt == PY_TYPE_INSTANCE or bt >= PY_TYPE_USER_CLASS_START)
            and pcc_capi_is_cext_type_tag(bt) == 0):
        # str's sq_concat takes a str subclass instance by its value,
        # unless its class answers the reflected operator itself.
        right_cls = pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(right_cls) == 0 and ptr_is_null(py_class_lookup(right_cls, cstr("__radd__"))) != 0:
            right_text = py_str_payload(b)
            if ptr_is_null(right_text) == 0:
                return py_str_concat(a, right_text)
    if ((at == PY_TYPE_BYTES or at == PY_TYPE_BYTEARRAY)
            and (bt == PY_TYPE_INSTANCE or bt >= PY_TYPE_USER_CLASS_START)
            and pcc_capi_is_cext_type_tag(bt) == 0):
        # bytes_concat takes a bytes subclass instance by its buffer,
        # unless its class answers the reflected operator itself.
        right_cls = pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(right_cls) == 0 and ptr_is_null(py_class_lookup(right_cls, cstr("__radd__"))) != 0:
            right_bytes = py_bytes_payload(b)
            if ptr_is_null(right_bytes) == 0:
                return py_bytes_concat(a, right_bytes)
    if _has_class_operators(at) != 0 or _has_class_operators(bt) != 0:
        return _add_by_class(a, b)
    if (at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_int_add(a, b)
    if _complex_numeric_pair(at, bt) != 0:
        return py_complex_add(a, b)
    # A float with a non-number (``1.5 + "s"``) is the operand TypeError
    # below; py_float_add only coerces int, bool and float.
    if (at == PY_TYPE_FLOAT or at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_FLOAT or bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_float_add(a, b)
    if (at == PY_TYPE_BYTES or at == PY_TYPE_BYTEARRAY) and (bt == PY_TYPE_BYTES or bt == PY_TYPE_BYTEARRAY):
        return py_bytes_concat(a, b)
    return _add_by_sequence(a, b)


def _add_by_class(a, b):
    """``a + b`` with an instance of a program's class on either side."""
    parts = stack_alloc(2 * C_POINTER_SIZE)
    if py_inherited_operands(a, b, cstr("__add__"), cstr("__radd__"), parts) != 0:
        return py_obj_add(load_ptr(parts, 0), load_ptr(parts, C_POINTER_SIZE))
    if ptr_is_null(py_inherited_sequence(a, cstr("__add__"), cstr("__radd__"))) != 0:
        return py_user_binop_dispatch(
            a, b, cstr("__add__"), cstr("__radd__"), cstr("unsupported operand type(s) for +"))
    # A sequence joins after the number methods, and only ``b`` can have one.
    if _has_class_operators(_type_of(b)) != 0:
        selected = stack_alloc(8)
        result = py_user_special_dispatch(b, cstr("__radd__"), a, null(), 1, 0, null(), selected)
        if ptr_is_null(result) == 0:
            if ptr_eq(result, global_load_ptr("py_NotImplemented")) == 0:
                return result
            py_decref(result)
        elif py_err_occurred() != 0:
            return null()
    # The method may have changed either operand.
    left = py_inherited_sequence(a, cstr("__add__"), cstr("__radd__"))
    if ptr_is_null(left) != 0:
        return py_raise_binary_type_error(cstr("unsupported operand type(s) for +"), a, b)
    tag: int = _type_of(left)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return py_bytes_concat_like(left, b, a)
    right = _joined_sequence(tag, b)
    if ptr_is_null(right) == 0:
        return py_obj_add(left, right)
    if py_err_occurred() != 0:
        return null()
    return _add_by_sequence(left, b)


def _joined_sequence(tag: int, value):
    """The str, list or tuple (borrowed), as ``tag`` says, that ``value`` is
    or keeps; NULL for another value. bytes_concat asks for its own."""
    if is_tagged_int(value) != 0:
        return null()
    if tag == PY_TYPE_STR:
        return py_str_payload(value)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_payload(value)
    if tag == PY_TYPE_LIST:
        if _type_of(value) == PY_TYPE_LIST:
            return value
        if _has_class_operators(_type_of(value)) != 0:
            return py_container_subclass_storage(value, PY_TYPE_LIST)
    return null()


def _add_by_sequence(a, b):
    """The end of ``a + b`` once neither operand's number method answered: a
    builtin sequence ``a`` joins or refuses ``b``, and other types refuse."""
    at: int = _type_of(a)
    if at == PY_TYPE_STR:
        # str has no nb_add; its sq_concat raises for the right operand.
        return py_str_concat_error(b)
    # The other sequences' sq_concat raises for the right operand too.
    if at == PY_TYPE_LIST:
        return py_raise_type_named_error(cstr("can only concatenate list (not \""), b, cstr("\") to list"))
    if at == PY_TYPE_TUPLE:
        return py_raise_type_named_error(cstr("can only concatenate tuple (not \""), b, cstr("\") to tuple"))
    if at == PY_TYPE_BYTES or at == PY_TYPE_BYTEARRAY:
        # bytes_concat also takes a view's elements.
        return py_bytes_concat_like(a, b, a)
    return py_raise_binary_type_error(cstr("unsupported operand type(s) for +"), a, b)


@c_abi_export("py_obj_sub")
def py_obj_sub(a, b):
    # Generic ``a - b`` for dynamically-typed operands. Mirrors py_obj_add:
    # int/bool -> py_int_sub (bignum); any float -> py_float_sub (coerces the
    # other numeric operand); set - set -> py_set_difference.  Fixes
    # boxed-float ``-`` (e.g. ``obj.attr - n`` where attr is a float) which fell
    # to the i64 path and misread the boxed pointer.
    #
    # Subtraction is NOT numeric-only: `a - b` on sets is difference, and the
    # sibling bitwise dispatcher already handles set `&`, `|` and `^`.  Leaving
    # `-` out meant a set whose static type had widened to dyn -- e.g. after
    # `provided |= member` with a dynamically-typed `member` -- raised
    # "unsupported operand type(s) for -" while both operands were sets.  pcc1
    # hit exactly that selecting archive members.
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for -")))
        return null()
    if _plain_float_pair(a, b) != 0:
        return py_float_from_f64(_plain_float_value(a) - _plain_float_value(b))
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if (at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_int_sub(a, b)
    if (at == PY_TYPE_FLOAT or at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_FLOAT or bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_float_sub(a, b)
    if _complex_numeric_pair(at, bt) != 0:
        return py_complex_sub(a, b)
    if at == PY_TYPE_SET and bt == PY_TYPE_SET:
        return py_set_difference(a, b)
    if (
        pcc_capi_is_cext_type_tag(at) != 0
        or pcc_capi_is_cext_type_tag(bt) != 0
    ):
        return pcc_capi_cext_binary_number(a, b, 1)
    if _has_class_operators(at) != 0 or _has_class_operators(bt) != 0:
        return py_user_binop_dispatch(
            a,
            b,
            cstr("__sub__"),
            cstr("__rsub__"),
            cstr("unsupported operand type(s) for -"),
        )
    return py_raise_binary_type_error(cstr("unsupported operand type(s) for -"), a, b)


def _unsupported_operands_text(operator, a, b):
    """CPython: ``unsupported operand type(s) for <op>: 'A' and 'B'``.

    Returns a malloc'd C string (the caller frees it) or NULL.
    """
    left = _obj_type_name_cstr(a)
    right = _obj_type_name_cstr(b)
    total: int = strlen(operator) + strlen(left) + strlen(right) + 48
    buf = malloc(total)
    if ptr_is_null(buf) != 0:
        return null()
    pos: int = _cstr_append(buf, 0, cstr("unsupported operand type(s) for "))
    pos = _cstr_append(buf, pos, operator)
    pos = _cstr_append(buf, pos, cstr(": '"))
    pos = _cstr_append(buf, pos, left)
    pos = _cstr_append(buf, pos, cstr("' and '"))
    pos = _cstr_append(buf, pos, right)
    pos = _cstr_append(buf, pos, cstr("'"))
    store_i8(buf, pos, 0)
    return buf


@c_abi_export("py_raise_binary_type_error")
def py_raise_binary_type_error(prefix, a, b):
    """Raise CPython's ``<prefix>: 'A' and 'B'`` TypeError; returns NULL.

    ``prefix`` names the operation (``unsupported operand type(s) for +``);
    the type names come from the operands without allocating.
    """
    left = _obj_type_name_cstr(a)
    right = _obj_type_name_cstr(b)
    buf = malloc(strlen(prefix) + strlen(left) + strlen(right) + 16)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(3, prefix))
        return null()
    pos: int = _cstr_append(buf, 0, prefix)
    pos = _cstr_append(buf, pos, cstr(": '"))
    pos = _cstr_append(buf, pos, left)
    pos = _cstr_append(buf, pos, cstr("' and '"))
    pos = _cstr_append(buf, pos, right)
    pos = _cstr_append(buf, pos, cstr("'"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(3, buf))
    free(buf)
    return null()


@c_abi_export("py_raise_named_error")
def py_raise_named_error(kind: int, prefix, o, suffix):
    """Raise builtin exception ``kind`` with ``<prefix><type(o).__name__><suffix>``;
    returns NULL."""
    name = _obj_type_name_cstr(o)
    buf = malloc(strlen(prefix) + strlen(name) + strlen(suffix) + 1)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(kind, prefix))
        return null()
    pos: int = _cstr_append(buf, 0, prefix)
    pos = _cstr_append(buf, pos, name)
    pos = _cstr_append(buf, pos, suffix)
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(kind, buf))
    free(buf)
    return null()


@c_abi_export("py_raise_type_named_error")
def py_raise_type_named_error(prefix, o, suffix):
    """Raise TypeError ``<prefix><type(o).__name__><suffix>``; returns NULL."""
    return py_raise_named_error(3, prefix, o, suffix)


@c_abi_export("py_raise_argument_error")
def py_raise_argument_error(prefix, value):
    """Raise TypeError ``<prefix><type of value>``, NULL: Argument Clinic's
    "f() argument 1 must be str, not int", which names None, not its type."""
    if ptr_eq(value, global_load_ptr("py_None")) == 0:
        return py_raise_named_error(3, prefix, value, cstr(""))
    buf = malloc(strlen(prefix) + 5)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(3, prefix))
        return null()
    pos: int = _cstr_append(buf, _cstr_append(buf, 0, prefix), cstr("None"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(3, buf))
    free(buf)
    return null()


@c_abi_export("py_raise_conversion_result_error")
def py_raise_conversion_result_error(receiver, method_text, result):
    """CPython: ``X.__index__() must return an int, not float``; NULL.

    ``method_text`` is the part after the receiver's type name, for example
    ``.__index__() must return an int, not ``.
    """
    # Conversion errors use the full tp_name of a native extension type.
    owner = pcc_capi_cext_type_for_object(receiver)
    if not ptr_is_null(owner):
        receiver_name = load_ptr(owner, 32)
    else:
        receiver_name = _obj_type_name_cstr(receiver)
    result_name = _obj_type_name_cstr(result)
    buf = malloc(strlen(receiver_name) + strlen(method_text) + strlen(result_name) + 1)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(3, method_text))
        return null()
    pos: int = _cstr_append(buf, 0, receiver_name)
    pos = _cstr_append(buf, pos, method_text)
    pos = _cstr_append(buf, pos, result_name)
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(3, buf))
    free(buf)
    return null()


def _raise_unsupported_operands(operator, a, b):
    text = _unsupported_operands_text(operator, a, b)
    if ptr_is_null(text) != 0:
        py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s)")))
        return null()
    py_raise_owned(py_exc_new(3, text))
    free(text)
    return null()


@c_abi_export("py_obj_pow")
def py_obj_pow(a, b):
    """Generic ``a ** b`` (two-argument ``pow``) for dynamically typed operands.

    Integers keep exact power (a negative exponent goes to float_pow as in
    CPython), any float operand uses CPython's float_pow, complex operands
    complex power, and user classes ``__pow__``/``__rpow__`` with reflected
    and subclass-first dispatch.
    """
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        return _raise_unsupported_operands(cstr("** or pow()"), a, b)
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if (at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_int_pow(a, b)
    if (at == PY_TYPE_FLOAT or at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_FLOAT or bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_float_pow(a, b)
    if _complex_numeric_pair(at, bt) != 0:
        return py_complex_pow(a, b)
    if pcc_capi_is_cext_type_tag(at) != 0 or pcc_capi_is_cext_type_tag(bt) != 0:
        return pcc_capi_cext_binary_number(a, b, 5)
    if _has_class_operators(at) != 0 or _has_class_operators(bt) != 0:
        return py_user_binop_dispatch(
            a, b, cstr("__pow__"), cstr("__rpow__"),
            cstr("unsupported operand type(s) for ** or pow()"),
        )
    return _raise_unsupported_operands(cstr("** or pow()"), a, b)


def _pow_slot_kind(tag: int) -> int:
    """The nb_power slot CPython's ternary_op finds on a type.

    1 long_pow (int, bool), 2 float_pow, 3 complex_pow, 4 slot_nb_power (a
    Python class; it answers NotImplemented without __pow__/__rpow__), 0 none.
    """
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return 1
    if tag == PY_TYPE_FLOAT:
        return 2
    if tag == PY_TYPE_COMPLEX:
        return 3
    if _has_class_operators(tag) != 0:
        return 4
    return 0


def _instance_extends_builtin(o, tag: int) -> int:
    """Whether instance ``o``'s class has the builtin type ``tag`` on its MRO."""
    if is_tagged_int(o) != 0 or _is_instance_tag(_type_of(o)) == 0:
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    found: int = 0
    index: int = 0
    while found == 0 and index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if py_builtin_type_class_tag(owner) == tag:
            found = 1
        index = index + 1
    return found


def _complex_pow_operand(o) -> int:
    """complex_pow's TO_COMPLEX: 1 converts, 0 NotImplemented, -1 raised."""
    tag: int = _type_of(o)
    if tag == PY_TYPE_COMPLEX or tag == PY_TYPE_FLOAT or tag == PY_TYPE_BOOL:
        return 1
    if tag != PY_TYPE_INT:
        return 0
    if is_tagged_int(o) == 0:
        py_float_to_f64(o)
        if py_err_occurred() != 0:
            return -1
    return 1


def _ternary_pow_slot(kind: int, a, b, m, outcome):
    """Run one nb_power slot; outcome 1 result, 0 NotImplemented, -1 raised."""
    store_i64(outcome, 0, 0)
    if kind == 1:
        # long_pow answers NotImplemented unless all three are ints.
        if (_pow_slot_kind(_type_of(a)) == 1 and _pow_slot_kind(_type_of(b)) == 1
                and _pow_slot_kind(_type_of(m)) == 1):
            result = py_int_pow_mod(a, b, m)
            store_i64(outcome, 0, -1 if ptr_is_null(result) != 0 else 1)
            return result
        return null()
    if kind == 2:
        # float_pow refuses a modulus before it converts either operand.
        py_raise_owned(py_exc_new(3, cstr("pow() 3rd argument not allowed unless all arguments are integers")))
        store_i64(outcome, 0, -1)
        return null()
    if kind == 3:
        # complex_pow converts both operands first, then refuses the modulus.
        converted: int = _complex_pow_operand(a)
        if converted == 1:
            converted = _complex_pow_operand(b)
        if converted == 1:
            py_raise_owned(py_exc_new(2, cstr("complex modulo")))
            converted = -1
        if converted < 0:
            store_i64(outcome, 0, -1)
        return null()
    if kind == 4:
        handled = stack_alloc(8)
        store_i64(handled, 0, 0)
        result = py_user_ternary_dispatch(a, b, m, cstr("__pow__"), cstr("__rpow__"), handled)
        if load_i64(handled, 0) == 0:
            return null()
        store_i64(outcome, 0, -1 if ptr_is_null(result) != 0 else 1)
        return result
    return null()


def _raise_unsupported_ternary(a, b, m):
    """CPython: ``unsupported operand type(s) for ** or pow(): 'A', 'B', 'C'``."""
    first = _obj_type_name_cstr(a)
    second = _obj_type_name_cstr(b)
    third = _obj_type_name_cstr(m)
    buf = malloc(strlen(first) + strlen(second) + strlen(third) + 64)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for ** or pow()")))
        return null()
    pos: int = _cstr_append(buf, 0, cstr("unsupported operand type(s) for ** or pow(): '"))
    pos = _cstr_append(buf, pos, first)
    pos = _cstr_append(buf, pos, cstr("', '"))
    pos = _cstr_append(buf, pos, second)
    pos = _cstr_append(buf, pos, cstr("', '"))
    pos = _cstr_append(buf, pos, third)
    pos = _cstr_append(buf, pos, cstr("'"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(3, buf))
    free(buf)
    return null()


@c_abi_export("py_obj_ternary_pow")
def py_obj_ternary_pow(a, b, m):
    """``pow(base, exp, mod)``: CPython's ternary_op over nb_power.

    A None modulus is the binary protocol. Otherwise the base's slot runs
    first (the exponent's first when its class derives from the base's
    type), then the exponent's, then the modulus's when it differs from
    both. float_pow and complex_pow refuse any modulus; a Python class's
    __pow__/__rpow__ receive it (3.14+); the error names all three types.
    """
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0 or ptr_is_null(m) != 0:
        py_runtime_error_if_unset(cstr("pow"), cstr("missing operand"))
        return null()
    if ptr_eq(m, global_load_ptr("py_None")) != 0:
        return py_obj_pow(a, b)
    at: int = _type_of(a)
    if (pcc_capi_is_cext_type_tag(at) != 0 or pcc_capi_is_cext_type_tag(_type_of(b)) != 0
            or pcc_capi_is_cext_type_tag(_type_of(m)) != 0):
        powered = pcc_capi_cext_ternary_power(a, b, m)
        if ptr_eq(powered, global_load_ptr("py_NotImplemented")) == 0:
            return powered
        py_decref(powered)
        return _raise_unsupported_ternary(a, b, m)
    slot_v: int = _pow_slot_kind(at)
    slot_w: int = _pow_slot_kind(_type_of(b))
    if slot_w == slot_v:
        slot_w = 0
    outcome = stack_alloc(8)
    store_i64(outcome, 0, 0)
    result = null()
    if slot_v != 0:
        if slot_w == 4 and _instance_extends_builtin(b, at) != 0:
            result = _ternary_pow_slot(slot_w, a, b, m, outcome)
            if load_i64(outcome, 0) != 0:
                return result
            slot_w = 0
        result = _ternary_pow_slot(slot_v, a, b, m, outcome)
        if load_i64(outcome, 0) != 0:
            return result
    if slot_w != 0:
        result = _ternary_pow_slot(slot_w, a, b, m, outcome)
        if load_i64(outcome, 0) != 0:
            return result
    slot_z: int = _pow_slot_kind(_type_of(m))
    if slot_z != 0 and slot_z != slot_v and slot_z != slot_w:
        result = _ternary_pow_slot(slot_z, a, b, m, outcome)
        if load_i64(outcome, 0) != 0:
            return result
    return _raise_unsupported_ternary(a, b, m)


define_global_i32("pcc_binary_mul_values_map", 3)


@c_abi_export("py_obj_mul_values")
def py_obj_mul_values(a, b):
    """``a * b`` for borrowed operands: py_obj_mul_slots over owning roots
    of them, so a builtin sequence repeats by the index protocol (an int,
    a bool, an object with ``__index__``) and any other count raises
    ``can't multiply sequence by non-int``. NEW reference, or NULL with the
    error set."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    memset(slots, 0, 3 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_binary_mul_values_map"), slots)
    left = slots
    right = ptr_add(slots, C_POINTER_SIZE)
    output = ptr_add(slots, 2 * C_POINTER_SIZE)
    # The caller keeps both operands alive: dropping these owners never
    # releases the last reference.
    pcc_gc_store_root(left, a)
    pcc_gc_store_root(right, b)
    py_obj_mul_slots(left, right, output)
    pcc_gc_store_root(left, null())
    pcc_gc_store_root(right, null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(output)


def _is_repeat_sequence(tag: int) -> int:
    """1 for the builtin sequences ``*`` repeats."""
    if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return 1
    return 1 if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE else 0


@c_abi_export("py_obj_mul")
def py_obj_mul(a, b):
    # Generic ``a * b`` for dynamically-typed operands. int/bool -> py_int_mul;
    # any-float-numeric -> py_float_mul; sequence * int -> repetition (str via
    # py_str_repeat which takes a PyObject count, list/tuple via py_*_repeat
    # which take an i64 count -> unbox with py_int_value_i64). Fixes boxed-float
    # ``*`` (``obj.attr * n``) which fell to the i64 path.
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for *")))
        return null()
    if _plain_float_pair(a, b) != 0:
        return py_float_from_f64(_plain_float_value(a) * _plain_float_value(b))
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if (at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_int_mul(a, b)
    if (at == PY_TYPE_FLOAT or at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_FLOAT or bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        return py_float_mul(a, b)
    if _complex_numeric_pair(at, bt) != 0:
        return py_complex_mul(a, b)
    if at == PY_TYPE_STR and bt == PY_TYPE_INT:
        return py_str_repeat(a, b)
    if bt == PY_TYPE_STR and at == PY_TYPE_INT:
        return py_str_repeat(b, a)
    if at == PY_TYPE_LIST and bt == PY_TYPE_INT:
        return py_list_repeat(a, py_int_value_i64(b))
    if bt == PY_TYPE_LIST and at == PY_TYPE_INT:
        return py_list_repeat(b, py_int_value_i64(a))
    if at == PY_TYPE_TUPLE and bt == PY_TYPE_INT:
        return py_tuple_repeat(a, py_int_value_i64(b))
    if bt == PY_TYPE_TUPLE and at == PY_TYPE_INT:
        return py_tuple_repeat(b, py_int_value_i64(a))
    if (
        pcc_capi_is_cext_type_tag(at) != 0
        or pcc_capi_is_cext_type_tag(bt) != 0
    ):
        return pcc_capi_cext_binary_number(a, b, 2)
    if _is_repeat_sequence(at) != 0 or _is_repeat_sequence(bt) != 0:
        # Any other builtin sequence operand (a bool or __index__ count,
        # bytes, a count that is no int) takes the sequence repetition
        # protocol, which reaches py_obj_mul again only for no sequence.
        return py_obj_mul_values(a, b)
    if _has_class_operators(at) != 0 or _has_class_operators(bt) != 0:
        return py_user_binop_dispatch(
            a,
            b,
            cstr("__mul__"),
            cstr("__rmul__"),
            cstr("unsupported operand type(s) for *"),
        )
    return py_raise_binary_type_error(cstr("unsupported operand type(s) for *"), a, b)


def _union_operand_len(obj, tag: int) -> int:
    # A PEP 604 union member: a class object counts as one, and a tuple is an
    # already-built union being extended (`A | B | C` folds left).
    if tag == PY_TYPE_CLASS:
        return 1
    if tag == PY_TYPE_TUPLE:
        return py_tuple_len(obj)
    return -1


_BITWISE_LEFT = 0
_BITWISE_RIGHT = 1
_BITWISE_RESULT = 2
_BITWISE_ITEM = 3
_BITWISE_ERROR = 4
_BITWISE_SLOT_COUNT = 5
_BITWISE_INCOMING_COUNT = 2

define_global_i32("pcc_bitwise_borrowed_map", -2)
define_global_i32("pcc_bitwise_owned_map", 5)


def _bitwise_error(kind: int, message: c_ptr) -> int:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(kind, message))
    return -1


def _bitwise_adopt(slots: c_ptr, tokens: c_ptr, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = pcc_gc_foreign_lease_acquire(slot)
    if token < 0:
        return _bitwise_error(7, cstr("binary bitwise result lease failed"))
    store_i64(tokens, index * C_POINTER_SIZE, token)
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        return _bitwise_error(19, cstr("binary bitwise result allocation failed"))
    return -1 if py_err_occurred() != 0 else 0


def _bitwise_clear(slots: c_ptr, tokens: c_ptr, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = load_i64(tokens, index * C_POINTER_SIZE)
    if token >= 0:
        if pcc_gc_foreign_lease_release(slot, token) != 0:
            pcc_platform_abort()
            return
    store_i64(tokens, index * C_POINTER_SIZE, -1)
    pcc_gc_store_root(slot, null())


def _bitwise_drop(slots: c_ptr, tokens: c_ptr, index: int) -> None:
    error = ptr_add(slots, _BITWISE_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    _bitwise_clear(slots, tokens, index)
    py_clear_exception()
    py_tls_exc_swap_slot(error)


def _bitwise_union_join(slots: c_ptr, tokens: c_ptr, a_len: int, b_len: int, at: int, bt: int) -> int:
    # Preserve the existing tuple representation and member order. Each NEW
    # tuple getter owns a separate temporary until the destination retains it.
    result = ptr_add(slots, _BITWISE_RESULT * C_POINTER_SIZE)
    item = ptr_add(slots, _BITWISE_ITEM * C_POINTER_SIZE)
    store_ptr(result, 0, py_tuple_new(a_len + b_len))
    if _bitwise_adopt(slots, tokens, _BITWISE_RESULT) != 0:
        return -1
    side: int = 0
    position: int = 0
    while side < _BITWISE_INCOMING_COUNT:
        source = ptr_add(slots, side * C_POINTER_SIZE)
        tag: int = at if side == _BITWISE_LEFT else bt
        length: int = a_len if side == _BITWISE_LEFT else b_len
        index: int = 0
        while index < length:
            if tag == PY_TYPE_CLASS:
                py_tuple_set_item(load_ptr(result, 0), position, load_ptr(source, 0))
            else:
                store_ptr(item, 0, py_tuple_get(load_ptr(source, 0), index))
                if _bitwise_adopt(slots, tokens, _BITWISE_ITEM) != 0:
                    return -1
                py_tuple_set_item(load_ptr(result, 0), position, load_ptr(item, 0))
                _bitwise_drop(slots, tokens, _BITWISE_ITEM)
            if py_err_occurred() != 0:
                return -1
            position = position + 1
            index = index + 1
        side = side + 1
    return 0


def _metaclass_joins(a, b, at: int, bt: int) -> int:
    """Whether a metaclass defines ``a | b``. Its method goes before the one
    of type, which makes a union."""
    if at == PY_TYPE_CLASS and py_obj_special_present(a, cstr("__or__")) != 0:
        return 1
    if bt == PY_TYPE_CLASS and py_obj_special_present(b, cstr("__ror__")) != 0:
        return 1
    return 0


def _bitwise_body(slots: c_ptr, tokens: c_ptr, op: int) -> int:
    left = ptr_add(slots, _BITWISE_LEFT * C_POINTER_SIZE)
    right = ptr_add(slots, _BITWISE_RIGHT * C_POINTER_SIZE)
    result = ptr_add(slots, _BITWISE_RESULT * C_POINTER_SIZE)
    a = load_ptr(left, 0)
    b = load_ptr(right, 0)
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        return _bitwise_unsupported(op)
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if pcc_capi_is_cext_type_tag(at) != 0 or pcc_capi_is_cext_type_tag(bt) != 0:
        cext_op: int = 8
        if op == 1:
            cext_op = 10
        elif op == 2:
            cext_op = 9
        store_ptr(result, 0, pcc_capi_cext_binary_number(a, b, cext_op))
        return _bitwise_adopt(slots, tokens, _BITWISE_RESULT)
    if at == PY_TYPE_BOOL and bt == PY_TYPE_BOOL:
        # Both actual bool operands produce the canonical bool singleton.
        av: int = 1 if ptr_eq(a, global_load_ptr("py_True")) != 0 else 0
        bv: int = 1 if ptr_eq(b, global_load_ptr("py_True")) != 0 else 0
        value: int = av & bv
        if op == 1:
            value = av | bv
        elif op == 2:
            value = av ^ bv
        chosen = global_load_ptr("py_True") if value != 0 else global_load_ptr("py_False")
        py_incref(chosen)
        store_ptr(result, 0, chosen)
        return _bitwise_adopt(slots, tokens, _BITWISE_RESULT)
    if (at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        if op == 0:
            store_ptr(result, 0, py_int_and(a, b))
        elif op == 1:
            store_ptr(result, 0, py_int_or(a, b))
        else:
            store_ptr(result, 0, py_int_xor(a, b))
        return _bitwise_adopt(slots, tokens, _BITWISE_RESULT)
    if op == 1 and _metaclass_joins(a, b, at, bt) != 0:
        store_ptr(result, 0, py_user_binop_dispatch(a, b, cstr("__or__"), cstr("__ror__"), cstr("unsupported operand type(s) for |")))
        return _bitwise_adopt(slots, tokens, _BITWISE_RESULT)
    if op == 1:
        a_union: int = _union_operand_len(a, at)
        b_union: int = _union_operand_len(b, bt)
        if a_union >= 0 and b_union >= 0 and (at == PY_TYPE_CLASS or bt == PY_TYPE_CLASS):
            return _bitwise_union_join(slots, tokens, a_union, b_union, at, bt)
    if at == PY_TYPE_SET and bt == PY_TYPE_SET:
        if op == 0:
            store_ptr(result, 0, py_set_intersection(a, b))
        elif op == 1:
            store_ptr(result, 0, py_set_union(a, b))
        else:
            store_ptr(result, 0, py_set_symmetric_difference(a, b))
        return _bitwise_adopt(slots, tokens, _BITWISE_RESULT)
    if op == 1 and at == PY_TYPE_DICT and bt == PY_TYPE_DICT:
        store_ptr(result, 0, py_dict_new())
        if _bitwise_adopt(slots, tokens, _BITWISE_RESULT) != 0:
            return -1
        if py_dict_update_slots(result, left) != 0:
            return -1
        return py_dict_update_slots(result, right)
    if _has_class_operators(at) != 0 or _has_class_operators(bt) != 0:
        if op == 0:
            store_ptr(result, 0, py_user_binop_dispatch(a, b, cstr("__and__"), cstr("__rand__"), cstr("unsupported operand type(s) for &")))
        elif op == 1:
            store_ptr(result, 0, py_user_binop_dispatch(a, b, cstr("__or__"), cstr("__ror__"), cstr("unsupported operand type(s) for |")))
        else:
            store_ptr(result, 0, py_user_binop_dispatch(a, b, cstr("__xor__"), cstr("__rxor__"), cstr("unsupported operand type(s) for ^")))
        return _bitwise_adopt(slots, tokens, _BITWISE_RESULT)
    if op == 0:
        py_raise_binary_type_error(cstr("unsupported operand type(s) for &"), a, b)
    elif op == 1:
        py_raise_binary_type_error(cstr("unsupported operand type(s) for |"), a, b)
    else:
        py_raise_binary_type_error(cstr("unsupported operand type(s) for ^"), a, b)
    return -1


def _bitwise_unsupported(op: int) -> int:
    if op == 0:
        return _bitwise_error(3, cstr("unsupported operand type(s) for &"))
    if op == 1:
        return _bitwise_error(3, cstr("unsupported operand type(s) for |"))
    return _bitwise_error(3, cstr("unsupported operand type(s) for ^"))


def _py_obj_bitwise_dispatch(a, b, op: int):
    if ptr_is_null(a) == 0 and ptr_is_null(b) == 0 and _type_of(a) == PY_TYPE_INT and _type_of(b) == PY_TYPE_INT:
        # Two ints run no code of the program, and the caller keeps them.
        if op == 0:
            return py_int_and(a, b)
        if op == 1:
            return py_int_or(a, b)
        return py_int_xor(a, b)
    # Incoming values are borrowed from live caller owners. Register their
    # updateable slots before any new owner frame or input-copy operation.
    borrowed = stack_alloc(_BITWISE_INCOMING_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, 0, a)
    store_ptr(borrowed, C_POINTER_SIZE, b)
    pcc_gc_frame_enter(global_addr("pcc_bitwise_borrowed_map"), borrowed)
    slots = stack_alloc(_BITWISE_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_BITWISE_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _BITWISE_SLOT_COUNT * C_POINTER_SIZE)
    index: int = 0
    while index < _BITWISE_SLOT_COUNT:
        store_i64(tokens, index * C_POINTER_SIZE, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_bitwise_owned_map"), slots)
    status: int = 0
    index = 0
    while index < _BITWISE_INCOMING_COUNT and status == 0:
        token: int = pcc_gc_root_copy_borrowed_lease(ptr_add(slots, index * C_POINTER_SIZE), ptr_add(borrowed, index * C_POINTER_SIZE))
        store_i64(tokens, index * C_POINTER_SIZE, token)
        if token < 0:
            status = _bitwise_error(7, cstr("binary bitwise input owner copy failed"))
        index = index + 1
    if status == 0:
        status = _bitwise_body(slots, tokens, op)
    if py_err_occurred() != 0:
        status = -1
    error = ptr_add(slots, _BITWISE_ERROR * C_POINTER_SIZE)
    result = ptr_add(slots, _BITWISE_RESULT * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, _BITWISE_INCOMING_COUNT * C_POINTER_SIZE)
    _bitwise_clear(slots, tokens, _BITWISE_ITEM)
    _bitwise_clear(slots, tokens, _BITWISE_RIGHT)
    _bitwise_clear(slots, tokens, _BITWISE_LEFT)
    if status != 0:
        _bitwise_clear(slots, tokens, _BITWISE_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token = load_i64(tokens, _BITWISE_RESULT * C_POINTER_SIZE)
    if token >= 0 and pcc_gc_foreign_lease_release(result, token) != 0:
        pcc_platform_abort()
        return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


@c_abi_export("py_obj_and")
def py_obj_and(a, b):
    return _py_obj_bitwise_dispatch(a, b, 0)


@c_abi_export("py_obj_or")
def py_obj_or(a, b):
    kind: int = 0
    if ptr_is_null(a) == 0 and ptr_is_null(b) == 0:
        kind = _joined_kind(_type_or_kind(a), _type_or_kind(b))
    if kind < 0:
        return pcc_capi_cext_binary_number(a, b, 10)  # nb_or
    if kind > 0 and _metaclass_joins(a, b, _type_of(a), _type_of(b)) == 0:
        # type.__or__ / __ror__: a union of types (types.UnionType); the
        # types module answers NotImplemented for an operand it rejects.
        union = py_type_union_or(a, b)
        if ptr_is_null(union) != 0:
            if (py_err_occurred() == 0 and _names_a_type(a) != 0 and _names_a_type(b) != 0):
                _raise_union_unavailable()
            if py_err_occurred() != 0:
                return null()
        elif ptr_eq(union, global_load_ptr("py_NotImplemented")) != 0:
            py_decref(union)
        else:
            return union
    return _py_obj_bitwise_dispatch(a, b, 1)


def _names_a_type(value) -> int:
    if ptr_eq(value, global_load_ptr("py_None")) != 0:
        return 1
    return 1 if _type_or_kind(value) > 0 else 0


def _joined_kind(left: int, right: int) -> int:
    """The _type_or_kind of the ``|`` that answers for these operands."""
    if left < 0 or right < 0:
        return -1
    return 1 if left + right > 0 else 0


def _type_or_kind(value) -> int:
    """1 for a type with ``|`` from type.__or__, -1 for a type whose C
    metatype has its own, 0 for any other object."""
    tag: int = _type_of(value)
    if tag == PY_TYPE_CLASS:
        return 1
    if tag != PY_TYPE_NONE and pcc_capi_is_cext_type_tag(tag) == 0:
        return 0
    if ptr_eq(value, global_load_ptr("py_None")) != 0 or pcc_capi_is_type_object_value(value) == 0:
        return 0
    metatype = load_ptr(value, 16)  # ob_type
    if ptr_is_null(metatype) != 0:
        return 1
    number = load_ptr(metatype, 104)  # tp_as_number
    if ptr_is_null(number) != 0 or ptr_is_null(load_ptr(number, 120)) != 0:  # nb_or
        return 1
    return -1


def _registered_type_ctor(union: int):
    if union != 0:
        return global_load_ptr("pcc_type_union_ctor")
    return global_load_ptr("pcc_type_alias_ctor")


def _type_ctor(union: int):
    """types.GenericAlias (``union`` 0) or ``|`` of types (1); the first use
    imports the compiled ``_pcc_type_alias`` module, whose initialization
    registers both. NULL without an exception when the program does not
    contain that module."""
    ctor = _registered_type_ctor(union)
    if ptr_is_null(ctor) == 0:
        return ctor
    module = py_linked_module_import(cstr("_pcc_type_alias"))
    if ptr_is_null(module) != 0:
        py_clear_exception()
        return null()
    py_decref(module)
    return _registered_type_ctor(union)


@c_abi_export("py_typing_attr")
def py_typing_attr(name):
    """typing's run-time value ``name`` (Generic, Protocol, TypeVar), a new
    reference. pcc resolves typing imports at compile time; the values live
    in the owned _typing module, which a program whose source uses them
    contains. NULL with the import's exception when it is missing."""
    module = py_linked_module_import(cstr("_typing"))
    if ptr_is_null(module) != 0:
        return null()
    value = py_obj_getattr(module, name)
    py_decref(module)
    return value


@c_abi_export("py_typing_base")
def py_typing_base(name):
    """typing.Generic or typing.Protocol for a class statement's base array,
    BORROWED: the _typing module, which sys.modules keeps, holds it, and
    py_class_new takes the class's own reference. NULL with the exception
    when the program lacks _typing."""
    value = py_typing_attr(name)
    if ptr_is_null(value) == 0:
        py_decref(value)
    return value


def _func_own_member(name) -> int:
    """1 for a member that CPython's function type keeps in the function
    itself. Its slot holds these; any other name is in ``__dict__``."""
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return 0
    # The longest names in this fixed set are __annotations__ and
    # __type_params__. Longer decorator attributes are ordinary keys.
    if strlen(name) > 15:
        return 0
    if (_cstr_is_dunder_name(name) != 0 or _cstr_is_dunder_qualname(name) != 0
            or _cstr_is_dunder_doc(name) != 0 or _cstr_is_dunder_code(name) != 0
            or _cstr_is_dunder_defaults(name) != 0):
        return 1
    if (strcmp(name, cstr("__module__")) == 0 or strcmp(name, cstr("__kwdefaults__")) == 0
            or strcmp(name, cstr("__annotations__")) == 0 or strcmp(name, cstr("__annotate__")) == 0
            or strcmp(name, cstr("__type_params__")) == 0 or strcmp(name, cstr("__closure__")) == 0):
        return 1
    return 0


def _func_member_dict(func, create: int):
    """BORROWED dict of the function's own members (_func_own_member) and,
    under ``__dict__``, its attribute dictionary. NULL when absent, unless
    ``create``; then only with an exception."""
    members = pcc_gc_load_ptr(func, ptr_add(func, 88))
    if ptr_is_null(members) != 0 and create != 0:
        members = py_dict_new()
        if ptr_is_null(members) != 0:
            return null()
        pcc_gc_store_ptr(func, ptr_add(func, 88), members)
        py_decref(members)
    return members


def _function_attribute_key(name):
    """NEW key for an attribute operation. The existing name table owns
    the pinned string, never a function's dictionary or its contents.
    """
    key = pcc_cached_name_key(name)
    if ptr_is_null(key) != 0:
        return py_str_new(name, strlen(name))
    py_incref(key)
    return key


def _func_attribute_dict(func, create: int):
    """BORROWED ``func.__dict__``, which the function keeps. NULL when no
    attribute was ever set, unless ``create``; then only with an exception."""
    members = _func_member_dict(func, create)
    if ptr_is_null(members) != 0:
        return null()
    key = py_str_new(cstr("__dict__"), 8)
    if ptr_is_null(key) != 0:
        return null()
    attrs = py_dict_get(members, key)
    if ptr_is_null(attrs) != 0 and create != 0 and py_err_occurred() == 0:
        attrs = py_dict_new()
        if ptr_is_null(attrs) == 0:
            py_dict_set(members, key, attrs)
    py_decref(key)
    if ptr_is_null(attrs) == 0:
        py_decref(attrs)
    return attrs


@c_abi_export("pcc_function_set_self")
def _function_set_self(func, cls) -> int:
    """Make ``cls`` the ``__self__`` of its ``__new__``. 0, or -1."""
    members = _func_member_dict(func, 1)
    key = py_str_new(cstr("__self__"), 8)
    if ptr_is_null(members) == 0 and ptr_is_null(key) == 0:
        py_dict_set(members, key, cls)
    py_decref(key)
    return -1 if py_err_occurred() != 0 else 0


def _builtin_function_self(func):
    """NEW ``__self__`` of a builtin function: the type of a ``__new__``, or
    the function's module, once imported."""
    members = _func_member_dict(func, 0)
    if ptr_is_null(members) == 0:
        key = py_str_new(cstr("__self__"), 8)
        if ptr_is_null(key) != 0:
            return null()
        cls = py_dict_get(members, key)
        py_decref(key)
        if ptr_is_null(cls) == 0 or py_err_occurred() != 0:
            return cls
    name = py_obj_getattr_maybe(func, cstr("__module__"))
    if ptr_is_null(name) != 0:
        return null()
    module = null()
    if is_tagged_int(name) == 0 and _type_of(name) == PY_TYPE_STR:
        module = py_sys_modules_import_cached(py_str_utf8(name))
    py_decref(name)
    return module


def _func_closure(func, name, fallback):
    """NEW ``func.__closure__``; the function keeps the cells it showed."""
    cells = py_func_closure(func)
    if ptr_is_null(cells) != 0:
        return _getattr_missing(func, name, fallback)
    if ptr_eq(cells, global_load_ptr("py_None")) == 0:
        members = _func_member_dict(func, 1)
        key = py_str_new(name, strlen(name))
        if ptr_is_null(members) != 0 or ptr_is_null(key) != 0:
            return null()
        py_dict_set(members, key, cells)
        py_decref(key)
    return cells


define_global_i32("pcc_type_ctor_inputs_map", -3)
define_global_i32("pcc_type_ctor_result_map", 1)


def _type_ctor_call(ctor, a, b):
    """Apply the registered alias or union constructor to the two live inputs.

    The registration and caller keep all three values alive. Register their
    positions across the call. The vector binder owns its fallback, including
    any private tuple it needs. Only the result transfers to this caller.
    """
    if py_obj_call_context_is_deferred() != 0 or py_err_occurred() != 0:
        return _type_ctor_packed(ctor, a, b)
    inputs = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(inputs, 0, ctor)
    store_ptr(inputs, C_POINTER_SIZE, a)
    store_ptr(inputs, 2 * C_POINTER_SIZE, b)
    pcc_gc_frame_enter(global_addr("pcc_type_ctor_inputs_map"), inputs)
    sources = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(sources, 0, ptr_add(inputs, C_POINTER_SIZE))
    store_ptr(sources, C_POINTER_SIZE, ptr_add(inputs, 2 * C_POINTER_SIZE))
    result = stack_alloc(C_POINTER_SIZE)
    store_ptr(result, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_type_ctor_result_map"), result)
    status: int = py_obj_call_vector_borrowed_roots(inputs, null(), sources, 2, result, 0)
    if status != 0:
        pcc_gc_store_root(result, null())
    pcc_gc_frame_leave(result)
    pcc_gc_frame_leave(inputs)
    return pcc_gc_take_slot(result)


def _type_ctor_packed(ctor, a, b):
    args = py_tuple_new(2)
    if ptr_is_null(args) != 0:
        return null()
    py_tuple_set_item(args, 0, a)
    py_tuple_set_item(args, 1, b)
    result = py_obj_call(ctor, args, null())
    py_decref(args)
    return result


@c_abi_export("py_register_type_alias_constructors")
def py_register_type_alias_constructors(alias_ctor, union_ctor, union_class) -> None:
    """Publish the owned types module's GenericAlias, | of types and union
    class. Each keeps one permanent reference; the first registration stays."""
    if (ptr_is_null(alias_ctor) != 0 or ptr_is_null(union_ctor) != 0
            or ptr_is_null(union_class) != 0):
        return
    if ptr_is_null(global_load_ptr("pcc_type_alias_ctor")) == 0:
        return
    py_incref(alias_ctor)
    py_incref(union_ctor)
    py_incref(union_class)
    global_store_ptr("pcc_type_union_class", union_class)
    global_store_ptr("pcc_type_union_ctor", union_ctor)
    global_store_ptr("pcc_type_alias_ctor", alias_ctor)


@c_abi_export("py_builtin_generic_alias")
def py_builtin_generic_alias(cls, key):
    """``cls[key]`` for list, tuple, dict, set, type, memoryview and
    ReferenceType: a types.GenericAlias (NEW). NULL without an exception for
    anything else."""
    return py_inherited_generic_alias(cls, cls, key)


@c_abi_export("py_inherited_generic_alias")
def py_inherited_generic_alias(base, cls, key):
    """``cls[key]`` where ``cls`` gets ``__class_getitem__`` from its builtin
    ``base``; py_builtin_generic_alias's answer."""
    tag: int = py_builtin_type_class_tag(base)
    if (tag != PY_TYPE_LIST and tag != PY_TYPE_TUPLE and tag != PY_TYPE_DICT
            and tag != PY_TYPE_SET and tag != -6 and tag != PY_TYPE_CLASS
            and tag != PY_TYPE_MEMORYVIEW and tag != PY_TYPE_WEAKREF):
        return null()
    ctor = _type_ctor(0)
    if ptr_is_null(ctor) != 0:
        return null()
    return _type_ctor_call(ctor, cls, key)


@c_abi_export("py_generic_alias_new")
def py_generic_alias_new(origin, args):
    """types.GenericAlias(origin, args), NEW; NULL with an exception."""
    ctor = _type_ctor(0)
    if ptr_is_null(ctor) != 0:
        py_raise_owned(py_exc_new(11, cstr("PCC-PY-GENERIC-ALIAS-UNAVAILABLE: this program was compiled without the module that makes a generic alias")))
        return null()
    return _type_ctor_call(ctor, origin, args)


@c_abi_export("py_typing_union")
def py_typing_union(a, b):
    """``a | b`` where one is an object of the _typing module (NEW)."""
    union = py_type_union_or(a, b)
    if ptr_is_null(union) != 0 and py_err_occurred() == 0:
        _raise_union_unavailable()
    return union


def _raise_union_unavailable() -> None:
    py_raise_owned(py_exc_new(11, cstr("PCC-PY-TYPE-UNION-UNAVAILABLE: this program was compiled without the module that makes a union of types")))


def py_type_union_or(a, b):
    """``a | b`` through the types module (NEW, possibly NotImplemented);
    NULL without an exception before it is registered."""
    ctor = _type_ctor(1)
    if ptr_is_null(ctor) != 0:
        return null()
    return _type_ctor_call(ctor, a, b)


def _type_union_args(value):
    """The ``__args__`` (NEW) of a union of types, else NULL without an exception."""
    union_class = global_load_ptr("pcc_type_union_class")
    if ptr_is_null(union_class) != 0 or ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return null()
    if _is_instance_tag(_type_of(value)) == 0:
        return null()
    if ptr_eq(pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET)), union_class) == 0:
        return null()
    return py_obj_getattr(value, cstr("__args__"))


@c_abi_export("py_obj_xor")
def py_obj_xor(a, b):
    return _py_obj_bitwise_dispatch(a, b, 2)


def _py_obj_shift_dispatch(a, b, op: int):
    if is_tagged_int(a) != 0 and is_tagged_int(b) != 0:
        if op == 0:
            return py_int_shl(a, b)
        return py_int_shr(a, b)
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        if op == 0:
            py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for <<")))
        else:
            py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for >>")))
        return null()
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if (
        pcc_capi_is_cext_type_tag(at) != 0
        or pcc_capi_is_cext_type_tag(bt) != 0
    ):
        if op == 0:
            return pcc_capi_cext_binary_number(a, b, 6)
        return pcc_capi_cext_binary_number(a, b, 7)
    if (at == PY_TYPE_INT or at == PY_TYPE_BOOL) and (bt == PY_TYPE_INT or bt == PY_TYPE_BOOL):
        if op == 0:
            return py_int_shl(a, b)
        return py_int_shr(a, b)
    if _has_class_operators(at) != 0 or _has_class_operators(bt) != 0:
        if op == 0:
            return py_user_binop_dispatch(
                a,
                b,
                cstr("__lshift__"),
                cstr("__rlshift__"),
                cstr("unsupported operand type(s) for <<"),
            )
        return py_user_binop_dispatch(
            a,
            b,
            cstr("__rshift__"),
            cstr("__rrshift__"),
            cstr("unsupported operand type(s) for >>"),
        )
    if op == 0:
        return py_raise_binary_type_error(cstr("unsupported operand type(s) for <<"), a, b)
    return py_raise_binary_type_error(cstr("unsupported operand type(s) for >>"), a, b)


@c_abi_export("py_obj_lshift")
def py_obj_lshift(a, b):
    return _py_obj_shift_dispatch(a, b, 0)


@c_abi_export("py_obj_rshift")
def py_obj_rshift(a, b):
    return _py_obj_shift_dispatch(a, b, 1)


@c_abi_export("py_obj_truediv")
def py_obj_truediv(a, b):
    # Python true division (``a / b``) for dynamically-typed operands:
    # numeric operands divide as
    # doubles (always producing a float, like CPython); anything else defers to
    # the ``__truediv__`` dunder. A tagged int has no ``__truediv__`` attribute,
    # so routing DynType ``/`` straight to the dunder raised AttributeError.
    if ptr_is_null(a) != 0 or ptr_is_null(b) != 0:
        py_raise_owned(py_exc_new(3, cstr("unsupported operand type(s) for /")))
        return null()
    if _plain_float_pair(a, b) != 0:
        divisor: float = _plain_float_value(b)
        if divisor != 0.0:
            return py_float_from_f64(_plain_float_value(a) / divisor)
    at: int = _type_of(a)
    bt: int = _type_of(b)
    a_num: int = 0
    if at == PY_TYPE_INT or at == PY_TYPE_BOOL or at == PY_TYPE_FLOAT:
        a_num = 1
    b_num: int = 0
    if bt == PY_TYPE_INT or bt == PY_TYPE_BOOL or bt == PY_TYPE_FLOAT:
        b_num = 1
    if a_num == 1 and b_num == 1:
        if at != PY_TYPE_FLOAT and bt != PY_TYPE_FLOAT:
            return py_int_truediv(a, b)
        bd: float = py_float_to_f64(b)
        if bd == 0.0:
            py_raise_owned(py_exc_new(9, cstr("division by zero")))
            return null()
        ad: float = py_float_to_f64(a)
        if py_err_occurred() != 0:
            return null()
        return py_float_from_f64(ad / bd)
    if _complex_numeric_pair(at, bt) != 0:
        return py_complex_div(a, b)
    if (
        pcc_capi_is_cext_type_tag(at) != 0
        or pcc_capi_is_cext_type_tag(bt) != 0
    ):
        # 12 = true_divide in the port op table (3 is remainder there; the
        # old C shim table used 3 for true divide).
        return pcc_capi_cext_binary_number(a, b, 12)
    # Non-numeric: full dunder protocol (__truediv__, NotImplemented,
    # reflected __rtruediv__) — the old call_method1 defer only tried
    # the LHS.
    return py_user_binop_dispatch(
        a,
        b,
        cstr("__truediv__"),
        cstr("__rtruediv__"),
        cstr("unsupported operand type(s) for /"),
    )


def _type_name_cstr_for_tag(tag: int):
    if tag == PY_TYPE_ELLIPSIS:
        return cstr("ellipsis")
    if tag == PY_TYPE_FUNC:
        return cstr("function")
    if tag == -4:
        return cstr("builtin_function_or_method")
    if tag == -5:
        return cstr("method")
    if tag == -6:
        return cstr("frozenset")
    if tag == -7:
        return cstr("wrapper_descriptor")
    if tag == -8:
        return cstr("method-wrapper")
    if tag == -9:
        return cstr("method_descriptor")
    if tag == PY_TYPE_NOTIMPLEMENTED:
        return cstr("NotImplementedType")
    if tag == PY_TYPE_NONE:
        return cstr("NoneType")
    if tag == PY_TYPE_BOOL:
        return cstr("bool")
    if tag == PY_TYPE_INT:
        return cstr("int")
    if tag == PY_TYPE_FLOAT:
        return cstr("float")
    if tag == PY_TYPE_STR:
        return cstr("str")
    if tag == PY_TYPE_LIST:
        return cstr("list")
    if tag == PY_TYPE_DICT:
        return cstr("dict")
    if tag == PY_TYPE_TUPLE:
        return cstr("tuple")
    if tag == PY_TYPE_SET:
        return cstr("set")
    if tag == PY_TYPE_CLASS:
        return cstr("type")
    if tag == PY_TYPE_COMPLEX:
        return cstr("complex")
    if tag == PY_TYPE_BYTES:
        return cstr("bytes")
    if tag == PY_TYPE_BYTEARRAY:
        return cstr("bytearray")
    if tag == PY_TYPE_MEMORYVIEW:
        return cstr("memoryview")
    if tag == PY_TYPE_COROUTINE:
        return cstr("coroutine")
    if tag == PY_TYPE_GEN:
        return cstr("generator")
    if tag == PY_TYPE_STATICMETHOD:
        return cstr("staticmethod")
    if tag == PY_TYPE_CLASSMETHOD:
        return cstr("classmethod")
    if tag == PY_TYPE_PROPERTY:
        return cstr("property")
    if tag == PY_TYPE_CONTINUATION:
        return cstr("continuation")
    if tag == PY_TYPE_WEAKREF:
        return cstr("weakref.ReferenceType")
    if tag == PY_TYPE_VIRTUAL_THREAD:
        return cstr("virtual_thread")
    if tag == PY_TYPE_VTHREAD_CHANNEL:
        return cstr("vthread_channel")
    return cstr("object")


def _library_c_type(cls, name):
    """The tp_name of the C type that pcc's library writes as class ``cls``
    named ``name``, which has the module in it; ``name`` for other classes."""
    full = null()
    module = null()
    if _names_contain(cstr(" deque defaultdict OrderedDict "), name) != 0:
        module = cstr("collections")
        if strcmp(name, cstr("deque")) == 0:
            full = cstr("collections.deque")
        elif strcmp(name, cstr("defaultdict")) == 0:
            full = cstr("collections.defaultdict")
        else:
            full = cstr("collections.OrderedDict")
    elif _names_contain(cstr(" date datetime time timedelta timezone "), name) != 0:
        module = cstr("datetime")
        if strcmp(name, cstr("date")) == 0:
            full = cstr("datetime.date")
        elif strcmp(name, cstr("datetime")) == 0:
            full = cstr("datetime.datetime")
        elif strcmp(name, cstr("time")) == 0:
            full = cstr("datetime.time")
        elif strcmp(name, cstr("timedelta")) == 0:
            full = cstr("datetime.timedelta")
        else:
            full = cstr("datetime.timezone")
    elif strcmp(name, cstr("SimpleNamespace")) == 0:
        module = cstr("types")
        full = cstr("types.SimpleNamespace")
    elif strcmp(name, cstr("partial")) == 0:
        module = cstr("functools")
        full = cstr("functools.partial")
    elif strcmp(name, cstr("Decimal")) == 0:
        module = cstr("decimal")
        full = cstr("decimal.Decimal")
    elif strcmp(name, cstr("Match")) == 0:
        module = cstr("re")
        full = cstr("re.Match")
    elif strcmp(name, cstr("Pattern")) == 0:
        module = cstr("re")
        full = cstr("re.Pattern")
    elif strcmp(name, cstr("array")) == 0:
        module = cstr("array")
        full = cstr("array.array")
    elif strcmp(name, cstr("ProxyType")) == 0:
        module = cstr("weakref")
        full = cstr("weakref.ProxyType")
    elif strcmp(name, cstr("CallableProxyType")) == 0:
        module = cstr("weakref")
        full = cstr("weakref.CallableProxyType")
    if ptr_is_null(full) != 0:
        return name
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return name
    found = stack_alloc(C_POINTER_SIZE)
    store_ptr(found, 0, null())
    same: int = 0
    if _namespace_entry(attrs, cstr("__module__"), found) != 0:
        value = load_ptr(found, 0)
        if is_tagged_int(value) == 0 and load_i32(value, 8) == PY_TYPE_STR and strcmp(py_str_utf8(value), module) == 0:
            same = 1
        py_decref(value)
    if same != 0 and strcmp(module, cstr("datetime")) == 0:
        # _pydatetime.py's classes say they are datetime's.
        same = _defined_in_datetime(attrs, found)
    if same != 0:
        return full
    return name


def _namespace_entry(attrs, name, found) -> int:
    """Put a NEW reference to entry ``name`` of a class namespace into the
    empty word ``found``. 0 when there is none."""
    status: int = pcc_dict_get_name_bytes(attrs, name, strlen(name), found)
    if status >= 0:
        return status
    # A diagnostic setting sends every reference the ordinary way.
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return 0
    store_ptr(found, 0, py_dict_get(attrs, key))
    py_decref(key)
    return 0 if ptr_is_null(load_ptr(found, 0)) != 0 else 1


def _defined_in_datetime(attrs, found) -> int:
    """Whether __repr__ of the class with the namespace ``attrs`` is compiled
    from datetime.py. ``found`` is an empty scratch word."""
    store_ptr(found, 0, null())
    if _namespace_entry(attrs, cstr("__repr__"), found) == 0:
        return 1
    value = load_ptr(found, 0)
    definition = py_func_definition(value)
    here: int = 1
    if ptr_is_null(definition) == 0 and strcmp(load_ptr(definition, 0), cstr("datetime")) != 0:
        here = 0
    py_decref(value)
    return here


def _obj_type_name_cstr(o):
    """The type name CPython's messages show for ``o``, as a C string owned
    by the class or a constant: ``type(o).__name__``, or a C type's tp_name.

    It allocates nothing, so callers holding borrowed operands can use it.
    Only a diagnostic setting has it make the text of a key (_namespace_entry).
    """
    if ptr_is_null(o) != 0:
        return cstr("NoneType")
    tag: int = _type_of(o)
    if tag == PY_TYPE_CLASS:
        # type(cls) is its metaclass.
        metaclass = pcc_gc_load_ptr(o, ptr_add(o, PYCLASSOBJECT_METACLASS_OFFSET))
        if ptr_is_null(metaclass) == 0:
            return load_ptr(metaclass, PYCLASSOBJECT_NAME_OFFSET)
        return cstr("type")
    if tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(tag) != 0:
        # A C extension instance: its ob_type is a PyTypeObject, not a pcc
        # class, so the name comes from tp_name.
        cext_type = pcc_capi_cext_type_for_object(o)
        if ptr_is_null(cext_type) == 0:
            return _c_type_name(cext_type)
    if (tag == PY_TYPE_NONE and ptr_eq(o, global_load_ptr("py_None")) == 0
            and pcc_capi_is_type_object_value(o) != 0):
        # A C extension type object: its metatype's name, or type.
        meta = pcc_capi_type(o)
        if ptr_is_null(meta) == 0 and ptr_eq(meta, global_addr("PyType_Type")) == 0:
            return _c_type_name(meta)
        return cstr("type")
    if _is_instance_tag(tag) != 0:
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls) == 0:
            cls_name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
            if ptr_is_null(cls_name) == 0:
                return _library_c_type(cls, cls_name)
    if tag == PY_TYPE_EXC:  # PY_TYPE_EXC
        cls = pcc_gc_load_ptr(o, ptr_add(o, 16))
        if ptr_is_null(cls) == 0:
            cls_name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
            if ptr_is_null(cls_name) == 0:
                return cls_name
    if tag == PY_TYPE_FILE:
        kind: int = py_file_type_kind(o)
        if kind == 1:
            return cstr("_io.BufferedReader")
        if kind == 2:
            return cstr("_io.BufferedWriter")
        if kind == 3:
            return cstr("_io.BufferedRandom")
        if kind == 4:
            return cstr("_io.FileIO")
        return cstr("_io.TextIOWrapper")
    if tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        return _iter_kind_name(_iter_kind(o))
    if tag == PY_TYPE_FUNC:
        return _type_name_cstr_for_tag(_func_type_tag(o))
    if tag == PY_TYPE_SET and py_set_is_frozen(o) != 0:
        return cstr("frozenset")
    if tag == PY_TYPE_THREAD_LOCK:
        return cstr("_thread.lock")
    if tag == PY_TYPE_THREAD_RLOCK:
        return cstr("_thread.RLock")
    if tag == PY_TYPE_THREAD_EVENT:
        return cstr("Event")
    if tag == PY_TYPE_THREAD_CONDITION:
        return cstr("Condition")
    if tag == PY_TYPE_THREAD_SEMAPHORE:
        return cstr("Semaphore") if load_i64(o, 56) < 0 else cstr("BoundedSemaphore")
    if tag == PY_TYPE_CLASS:
        metaclass = py_class_metaclass(o)
        if ptr_is_null(metaclass) == 0:
            # The class keeps its metaclass, and so the text.
            meta_name = load_ptr(metaclass, PYCLASSOBJECT_NAME_OFFSET)
            py_decref(metaclass)
            if ptr_is_null(meta_name) == 0:
                return meta_name
    return _type_name_cstr_for_tag(tag)


def _c_type_name(type_obj):
    """A C type's tp_name, which CPython's messages show: with the module
    for a static or spec-made type ('numpy.ndarray')."""
    name = load_ptr(type_obj, 32)  # tp_name
    if ptr_is_null(name) != 0:
        return cstr("type")
    return name


@c_abi_export("py_func_type_tag")
def _func_type_tag(o) -> int:
    """PY_TYPE_FUNC, or the synthetic tag of another function type: -4 for
    builtin_function_or_method, -5 method, -7 wrapper_descriptor, -8
    method-wrapper and -9 method_descriptor."""
    kind: int = py_func_kind(o)
    if kind == 1:
        return -4
    if kind == 2:
        function = py_bound_method_function(o)
        member: int = _native_member_tag(function)
        if ptr_is_null(function) == 0:
            py_decref(function)
        if member == 0:
            return -5
        return -8 if member == -7 else -4
    member = _native_member_tag(o)
    return PY_TYPE_FUNC if member == 0 else member


def _native_member_tag(function) -> int:
    """The type tag of an unbound method of a builtin type; 0 for any other
    object. CPython makes a wrapper_descriptor for a slot of the type."""
    if ptr_is_null(function) != 0 or is_tagged_int(function) != 0 or load_i32(function, 8) != PY_TYPE_FUNC:
        return 0
    if (load_i32(function, 12) & PY_FLAG_FUNC_NATIVE_MEMBER) == 0:
        return 0
    name = load_ptr(function, 72)
    if ptr_is_null(name) != 0:
        return -9
    if strcmp(name, cstr("__new__")) == 0 or strcmp(name, cstr("maketrans")) == 0:
        return -4
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return -9
    if (_names_contain(cstr(" __repr__ __hash__ __call__ __str__ __getattribute__ __setattr__ __delattr__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __iter__ __next__ __get__ __set__ __delete__ __init__ __del__ __buffer__ __release_buffer__ __await__ __aiter__ __anext__ __len__ __getitem__ __setitem__ __delitem__ __contains__ __bool__ __int__ __float__ __index__ "), name) != 0
            or _names_contain(cstr(" __add__ __radd__ __iadd__ __sub__ __rsub__ __isub__ __mul__ __rmul__ __imul__ __mod__ __rmod__ __imod__ __divmod__ __rdivmod__ __pow__ __rpow__ __ipow__ __neg__ __pos__ __abs__ __invert__ __lshift__ __rlshift__ __ilshift__ __rshift__ __rrshift__ __irshift__ __and__ __rand__ __iand__ __xor__ __rxor__ __ixor__ __or__ __ror__ __ior__ __floordiv__ __rfloordiv__ __truediv__ __rtruediv__ __matmul__ __rmatmul__ "), name) != 0):
        return -7
    return -9


@c_abi_export("py_obj_type_name")
def py_obj_type_name(o):
    name = _obj_type_name_cstr(o)
    return py_str_new(name, strlen(name))


@c_abi_export("py_obj_type_dunder_name")
def py_obj_type_dunder_name(o):
    """NEW str ``type(o).__name__``. A C type's or a builtin type's name for
    messages can have the module in it ("numpy.ndarray", "re.Match"), and
    ``__name__`` is the part after its last dot; a Python class's is whole."""
    python_class: int = _names_python_class(o)
    if python_class != 0 and _type_of(o) != PY_TYPE_CLASS:
        name = load_ptr(pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)), PYCLASSOBJECT_NAME_OFFSET)
    else:
        name = _obj_type_name_cstr(o)
    length: int = strlen(name)
    start: int = 0
    if python_class == 0:
        at: int = 0
        while at < length:
            if load_i8(name, at) == 46:
                start = at + 1
            at = at + 1
    return py_str_new(ptr_add(name, start), length - start)


def _names_python_class(o) -> int:
    """Whether ``type(o)`` is a class made in Python, not a builtin type."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = _type_of(o)
    if tag == PY_TYPE_CLASS:
        return 1
    if _is_instance_tag(tag) == 0 or pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0 or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return 0
    return 1


@c_abi_export("py_obj_len")
def py_obj_len(o) -> int:
    if ptr_is_null(o) != 0:
        return 0
    tag: int = _type_of(o)
    if tag == PY_TYPE_LIST:
        return py_list_len(o)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_len(o)
    if tag == PY_TYPE_STR:
        return py_str_len(o)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return py_bytes_len(o)
    if tag == PY_TYPE_MEMORYVIEW:
        return py_memoryview_len(o)
    if tag == PY_TYPE_DICT:
        return py_dict_len(o)
    if tag == PY_TYPE_SET:
        return py_set_len(o)
    # Symmetric with py_obj_getitem: a cext object's length is its
    # mp_length/sq_length slot, not a Python __len__ (-1 = no slot).
    if pcc_capi_is_cext_type_tag(tag) != 0:
        cext_len: int = pcc_capi_cext_object_length(o)
        if cext_len >= 0:
            return cext_len
    if _is_instance_tag(tag) != 0 or tag == PY_TYPE_CLASS:
        if py_dict_view_kind(o) >= 0:
            return py_dict_view_len(o)
        if py_range_is(o) != 0:
            return py_range_len(o)
        # len(cls) calls the metaclass's __len__ (enum classes).
        return py_user_len_dispatch(o, null())
    return 0


@c_abi_export("py_builtin_len")
def py_builtin_len(o) -> int:
    """len(o): the length, or -1 with CPython's TypeError when o has none.

    py_obj_len answers 0 for an unsized object, which internal walkers rely
    on; the builtin raises "object of type 'int' has no len()".
    """
    if ptr_is_null(o) == 0:
        tag: int = _type_of(o)
        if (tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_STR
                or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY
                or tag == PY_TYPE_DICT or tag == PY_TYPE_SET):
            return py_obj_len(o)
        if tag == PY_TYPE_MEMORYVIEW:
            # A released or 0-dimension view has no length.
            viewed: int = py_memoryview_len(o)
            if py_err_occurred() != 0:
                return -1
            return viewed
        if pcc_capi_is_cext_type_tag(tag) != 0:
            cext_len: int = pcc_capi_cext_object_length(o)
            if cext_len >= 0 or py_err_occurred() != 0:
                return cext_len
        elif py_range_is(o) != 0:
            return py_range_len(o)
        elif _is_instance_tag(tag) != 0 or tag == PY_TYPE_CLASS:
            handled = stack_alloc(8)
            store_i64(handled, 0, 0)
            length: int = py_user_len_dispatch(o, handled)
            if py_err_occurred() != 0:
                return -1
            if load_i64(handled, 0) != 0:
                return length
    message = stack_alloc(160)
    prefix = cstr("object of type '")
    size: int = 0
    while load_i8(prefix, size) != 0:
        store_i8(message, size, load_i8(prefix, size))
        size = size + 1
    shown = _obj_type_name_cstr(o)
    index: int = 0
    while load_i8(shown, index) != 0 and index < 100:
        store_i8(message, size, load_i8(shown, index))
        size = size + 1
        index = index + 1
    suffix = cstr("' has no len()")
    index = 0
    while load_i8(suffix, index) != 0:
        store_i8(message, size, load_i8(suffix, index))
        size = size + 1
        index = index + 1
    store_i8(message, size, 0)
    py_raise_owned(py_exc_new(3, message))
    return -1


def _ord_append_decimal(message, size: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    if value == 0:
        store_i8(digits, 0, 48)
        count = 1
    while value > 0:
        store_i8(digits, count, 48 + value % 10)
        value = value // 10
        count = count + 1
    while count > 0:
        count = count - 1
        store_i8(message, size, load_i8(digits, count))
        size = size + 1
    return size


def _ord_append_text(message, size: int, text) -> int:
    index: int = 0
    while load_i8(text, index) != 0 and index < 100:
        store_i8(message, size, load_i8(text, index))
        size = size + 1
        index = index + 1
    return size


@c_abi_export("py_builtin_ord")
def py_builtin_ord(o) -> int:
    """ord(o): the code point of a one-character str (or str subclass), or
    the value of a one-byte bytes/bytearray; -1 with CPython's TypeError."""
    message = stack_alloc(200)
    size: int = 0
    if ptr_is_null(o) == 0 and is_tagged_int(o) == 0:
        length: int = -1
        payload = py_str_payload(o)
        if ptr_is_null(payload) == 0:
            length = py_str_len(payload)
            if length == 1:
                return py_str_ord(payload)
        else:
            tag: int = _type_of(o)
            if tag == PY_TYPE_BYTEARRAY:
                length = py_bytes_len(o)
                if length == 1:
                    item = py_obj_getitem_i64(o, 0)
                    value: int = py_int_value_i64(item)
                    py_decref(item)
                    return value
            else:
                # The argument keeps its immutable bytes payload alive. Read
                # it directly, without invoking a subclass's length or item
                # methods or allocating while the payload is borrowed.
                data = o
                if tag != PY_TYPE_BYTES:
                    data = py_bytes_payload(o)
                if ptr_is_null(data) == 0:
                    length = py_bytes_len(data)
                    if length == 1:
                        return load_i8(py_bytes_data_ptr(data), 0) & 255
        if length >= 0:
            size = _ord_append_text(message, size, cstr("ord() expected a character, but string of length "))
            size = _ord_append_decimal(message, size, length)
            size = _ord_append_text(message, size, cstr(" found"))
            store_i8(message, size, 0)
            py_raise_owned(py_exc_new(3, message))
            return -1
    size = _ord_append_text(message, size, cstr("ord() expected string of length 1, but "))
    size = _ord_append_text(message, size, _obj_type_name_cstr(o))
    size = _ord_append_text(message, size, cstr(" found"))
    store_i8(message, size, 0)
    py_raise_owned(py_exc_new(3, message))
    return -1


@c_abi_export("py_builtin_ord_at")
def py_builtin_ord_at(s, index: int) -> int:
    """ord(s[index]) for a str: IndexError when index is out of range."""
    code: int = py_str_ord_at_i64(s, index)
    if code < 0 and ptr_is_null(s) == 0:
        py_raise_owned(py_exc_new(5, cstr("string index out of range")))  # IndexError
    return code


def _key_is_slice(k) -> int:
    """Whether a subscript key is a slice object (``x[slice(1, 3)]``)."""
    if is_tagged_int(k) != 0 or _type_of(k) == PY_TYPE_INT:
        return 0
    return py_obj_is_slice(k)


def _slice_key_bounds(k, bounds) -> int:
    """A slice key's start, stop and step as NEW references in ``bounds``."""
    store_ptr(bounds, 0, py_instance_getattr(k, cstr("start")))
    store_ptr(bounds, 8, py_instance_getattr(k, cstr("stop")))
    store_ptr(bounds, 16, py_instance_getattr(k, cstr("step")))
    if (ptr_is_null(load_ptr(bounds, 0)) == 0 and ptr_is_null(load_ptr(bounds, 8)) == 0
            and ptr_is_null(load_ptr(bounds, 16)) == 0):
        return 0
    _slice_key_release(bounds)
    return -1


def _slice_key_release(bounds) -> None:
    index: int = 0
    while index < 3:
        bound = load_ptr(bounds, index * 8)
        if ptr_is_null(bound) == 0:
            py_decref(bound)
        index = index + 1


def _sequence_slice_key_getitem(o, k):
    # CPython's sequence __getitem__ takes a slice object as it takes a[lo:hi:step].
    bounds = stack_alloc(24)
    if _slice_key_bounds(k, bounds) != 0:
        return null()
    result = py_obj_slice(o, load_ptr(bounds, 0), load_ptr(bounds, 8), load_ptr(bounds, 16))
    _slice_key_release(bounds)
    return result


@c_abi_export("py_obj_getitem")
def py_obj_getitem(o, k):
    if ptr_is_null(o) != 0:
        return null()
    if ptr_is_null(k) != 0:
        return null()
    tag: int = _type_of(o)
    pcc_diagnostics_runtime_log_event_code(7, 1, tag, _type_of(k), o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return _c_object_getitem(o, k)
    if (tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_STR
            or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY):
        if _key_is_slice(k) != 0:
            return _sequence_slice_key_getitem(o, k)
    if tag == PY_TYPE_LIST:
        idx: int = py_sequence_index_i64(k, cstr("list indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return null()
        return py_list_get(o, idx)
    if tag == PY_TYPE_TUPLE:
        idx: int = py_sequence_index_i64(k, cstr("tuple indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return null()
        return py_tuple_get(o, idx)
    if tag == PY_TYPE_DICT:
        return py_dict_get(o, k)
    if tag == PY_TYPE_STR:
        return py_str_index(o, k)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        return py_bytes_getitem(o, k)
    if _is_instance_tag(tag) != 0 or tag == PY_TYPE_CLASS:
        if py_range_is(o) != 0:
            return py_range_getitem(o, k)
        # cls[key] calls the metaclass's __getitem__ (enum classes).
        return py_user_getitem_dispatch(o, k)
    if tag == PY_TYPE_NONE and pcc_capi_is_type_object_value(o) != 0:
        return _c_object_getitem(o, k)
    return null()


def _c_object_getitem(o, k):
    """``o[k]`` for an object of a C extension type. Such an object may be
    a type itself, whose metatype is a C type (numpy.dtype)."""
    out = pcc_capi_cext_object_getitem(o, k)
    if ptr_is_null(out) == 0 or py_err_occurred() != 0 or pcc_capi_is_type_object_value(o) == 0:
        return out
    return _c_type_getitem(o, k)


def _c_type_getitem(cls, key):
    """``cls[key]`` for a C extension type whose metatype has no subscript:
    PyObject_GetItem calls ``cls.__class_getitem__(key)``."""
    method = py_obj_getattr_maybe(cls, cstr("__class_getitem__"))
    if ptr_is_null(method) != 0 and py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:  # AttributeError
            return null()
        py_clear_exception()
    if ptr_is_null(method) != 0 or ptr_eq(method, global_load_ptr("py_None")) != 0:
        if ptr_is_null(method) == 0:
            py_decref(method)
        parts = stack_alloc(24)
        store_ptr(parts, 0, cstr("type '"))
        store_ptr(parts, 8, load_ptr(cls, 32))  # tp_name
        store_ptr(parts, 16, cstr("' is not subscriptable"))
        return pcc_class_super_raise_message(3, parts, 3)
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        py_decref(method)
        return null()
    py_tuple_set_item(args, 0, key)
    result = py_obj_call(method, args, null())
    py_decref(args)
    py_decref(method)
    return result


@c_abi_export("py_obj_getitem_i64")
def py_obj_getitem_i64(o, idx: int):
    if ptr_is_null(o) != 0:
        return null()
    tag: int = _type_of(o)
    pcc_diagnostics_runtime_log_event_code(7, 1, tag, 2, o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        key = py_int_from_i64(idx)
        out = _c_object_getitem(o, key)
        py_decref(key)
        return out
    if tag == PY_TYPE_LIST:
        return py_list_get(o, idx)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_get(o, idx)
    key = py_int_from_i64(idx)
    if tag == PY_TYPE_DICT:
        out = py_dict_get(o, key)
        py_decref(key)
        return out
    if tag == PY_TYPE_STR:
        out = py_str_index(o, key)
        py_decref(key)
        return out
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        out = py_bytes_getitem(o, key)
        py_decref(key)
        return out
    if _is_instance_tag(tag) != 0 or tag == PY_TYPE_CLASS:
        out = py_user_getitem_dispatch(o, key)
        py_decref(key)
        return out
    out = null()
    if tag == PY_TYPE_NONE and pcc_capi_is_type_object_value(o) != 0:
        out = _c_object_getitem(o, key)
    py_decref(key)
    return out


def _subscript_raise_missing(o, key) -> None:
    # Turn
    # the getitem primitives' silent NULL into the CPython exception.
    tag: int = _type_of(o)
    if tag == PY_TYPE_DICT:
        py_raise_owned(py_exc_new_with_value(4, key))  # PY_EXC_KEYERROR
        return
    if tag == PY_TYPE_LIST:
        py_raise_owned(py_exc_new(5, cstr("list index out of range")))  # PY_EXC_INDEXERROR
        return
    if tag == PY_TYPE_TUPLE:
        py_raise_owned(py_exc_new(5, cstr("tuple index out of range")))
        return
    if tag == PY_TYPE_STR:
        py_raise_owned(py_exc_new(5, cstr("string index out of range")))
        return
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        py_raise_owned(py_exc_new(5, cstr("index out of range")))
        return
    name = py_obj_type_name(o)
    quote = py_str_new(cstr("'"), 1)
    head = py_str_concat(quote, name)
    tail = py_str_new(cstr("' object is not subscriptable"), 29)
    message = py_str_concat(head, tail)
    py_decref(quote)
    py_decref(name)
    py_decref(head)
    py_decref(tail)
    py_raise_owned(py_exc_new_with_value(3, message))  # PY_EXC_TYPEERROR
    py_decref(message)


@c_abi_export("py_obj_subscript")
def py_obj_subscript(o, k):
    # User-level o[k]; py_obj_getitem keeps its silent-NULL contract for the
    # internal callers (tuple unpack, splat, capi shims).
    if is_tagged_int(k) != 0:
        item = pcc_list_item_alone(o, untag_int(k))
        if ptr_is_null(item) == 0:
            return item
    out = py_obj_getitem(o, k)
    if ptr_is_null(out) == 0:
        return out
    if ptr_is_null(o) != 0:
        return null()
    if ptr_is_null(k) != 0:
        return null()
    if py_err_occurred() != 0:
        return null()
    _subscript_raise_missing(o, k)
    return null()


@c_abi_export("py_obj_subscript_i64")
def py_obj_subscript_i64(o, idx: int):
    out = py_obj_getitem_i64(o, idx)
    if ptr_is_null(out) == 0:
        return out
    if ptr_is_null(o) != 0:
        return null()
    if py_err_occurred() != 0:
        return null()
    key = py_int_from_i64(idx)
    _subscript_raise_missing(o, key)
    py_decref(key)
    return null()


@c_abi_export("py_obj_del_slice")
def py_obj_del_slice(o, lo, hi, step) -> int:
    if ptr_is_null(o) != 0:
        return -1
    tag: int = _type_of(o)
    if tag == PY_TYPE_LIST:
        return py_list_del_slice(o, lo, hi, step)
    if tag == PY_TYPE_BYTEARRAY:
        return py_bytearray_del_slice(o, lo, hi, step)
    # As py_obj_set_slice: a slice is one more key to every other type.
    key = py_slice_new(lo, hi, step)
    if ptr_is_null(key) != 0:
        return -1
    status: int = py_obj_delete_subscript(o, key)
    py_decref(key)
    return status


@c_abi_export("py_obj_setitem")
def py_obj_setitem(o, k, v) -> int:
    if ptr_is_null(o) != 0:
        return -1
    if ptr_is_null(k) != 0:
        return -1
    tag: int = _type_of(o)
    pcc_diagnostics_runtime_log_event_code(7, 3, tag, _type_of(k), o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return pcc_capi_cext_object_setitem(o, k, v)
    if (tag == PY_TYPE_LIST or tag == PY_TYPE_BYTEARRAY) and _key_is_slice(k) != 0:
        bounds = stack_alloc(24)
        if _slice_key_bounds(k, bounds) != 0:
            return -1
        status: int = py_obj_set_slice(o, load_ptr(bounds, 0), load_ptr(bounds, 8), load_ptr(bounds, 16), v)
        _slice_key_release(bounds)
        return status
    if tag == PY_TYPE_LIST:
        idx: int = py_sequence_index_i64(k, cstr("list indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return -1
        # User-visible store: out-of-range raises catchable IndexError
        # (py_list_set stays the internal non-raising setter).
        return py_list_setitem(o, idx, v)
    if tag == PY_TYPE_DICT:
        py_dict_set(o, k, v)
        return 0
    if tag == PY_TYPE_BYTEARRAY:
        return py_bytearray_setitem(o, k, v)
    if tag == PY_TYPE_MEMORYVIEW:
        return py_memoryview_setitem(o, k, v)
    if _has_class_operators(tag) != 0:
        return py_user_setitem_dispatch(o, k, v, null())
    return -1


@c_abi_export("py_obj_setitem_i64")
def py_obj_setitem_i64(o, idx: int, v) -> int:
    if ptr_is_null(o) != 0:
        return -1
    tag: int = _type_of(o)
    pcc_diagnostics_runtime_log_event_code(7, 3, tag, 2, o)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        key = py_int_from_i64(idx)
        if ptr_is_null(key) != 0:
            return -1
        rc: int = pcc_capi_cext_object_setitem(o, key, v)
        py_decref(key)
        return rc
    if tag == PY_TYPE_LIST:
        # User-visible store: out-of-range raises catchable IndexError.
        return py_list_setitem(o, idx, v)
    key = py_int_from_i64(idx)
    if tag == PY_TYPE_DICT:
        py_dict_set(o, key, v)
        py_decref(key)
        return 0
    if tag == PY_TYPE_BYTEARRAY:
        rc: int = py_bytearray_setitem(o, key, v)
        py_decref(key)
        return rc
    if tag == PY_TYPE_MEMORYVIEW:
        rc: int = py_memoryview_setitem(o, key, v)
        py_decref(key)
        return rc
    if _has_class_operators(tag) != 0:
        rc: int = py_user_setitem_dispatch(o, key, v, null())
        py_decref(key)
        return rc
    py_decref(key)
    return -1


@c_abi_export("py_obj_delitem")
def py_obj_delitem(o, k) -> int:
    if ptr_is_null(o) != 0:
        return -1
    if ptr_is_null(k) != 0:
        return -1
    tag: int = _type_of(o)
    pcc_diagnostics_runtime_log_event_code(7, 4, tag, _type_of(k), o)
    if (tag == PY_TYPE_LIST or tag == PY_TYPE_BYTEARRAY) and _key_is_slice(k) != 0:
        bounds = stack_alloc(24)
        if _slice_key_bounds(k, bounds) != 0:
            return -1
        deleted: int = py_obj_del_slice(o, load_ptr(bounds, 0), load_ptr(bounds, 8), load_ptr(bounds, 16))
        _slice_key_release(bounds)
        return deleted
    if tag == PY_TYPE_LIST:
        idx: int = py_sequence_index_i64(k, cstr("list indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return -1
        # list_ass_item with no value: CPython's message, not pop()'s.
        count: int = py_list_len(o)
        if idx < 0:
            idx = idx + count
        if idx < 0 or idx >= count:
            py_raise_owned(py_exc_new(5, cstr("list assignment index out of range")))  # IndexError
            return -1
        popped = py_list_pop(o, idx)
        if ptr_is_null(popped) == 0:
            py_decref(popped)
        return 0
    if tag == PY_TYPE_BYTEARRAY:
        position: int = py_sequence_index_i64(k, cstr("bytearray indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return -1
        size: int = py_bytes_len(o)
        if position < 0:
            position = position + size
        if position < 0 or position >= size:
            py_raise_owned(py_exc_new(5, cstr("bytearray index out of range")))  # IndexError
            return -1
        low = py_int_from_i64(position)
        high = py_int_from_i64(position + 1)
        removed: int = py_bytearray_del_slice(o, low, high, null())
        py_decref(low)
        py_decref(high)
        return removed
    if tag == PY_TYPE_DICT:
        return py_dict_delitem(o, k)
    if tag == PY_TYPE_MEMORYVIEW:
        return py_memoryview_setitem(o, k, null())
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return pcc_capi_cext_object_setitem(o, k, null())
    if _has_class_operators(tag) != 0:
        return py_user_delitem_dispatch(o, k, null())
    return -1


def _sequence_took_index(o, key) -> int:
    """1 when a type with CPython's tp_as_sequence converts ``key`` to an
    index before it refuses the store or the deletion, as PyObject_SetItem
    and PyObject_DelItem do. The conversion may raise."""
    if _has_sequence_slots(o) == 0 or py_obj_has_index(key) == 0:
        return 0
    py_sequence_index_i64(key, cstr(""), cstr(""))
    return 1


def _has_sequence_slots(o) -> int:
    """Whether ``o``'s type has CPython's tp_as_sequence."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = _type_of(o)
    if tag == PY_TYPE_TUPLE or tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_SET:
        return 1
    return _is_instance_tag(tag)


@c_abi_export("py_obj_assign_subscript")
def py_obj_assign_subscript(o, key, value) -> int:
    if is_tagged_int(key) != 0 and pcc_list_store_alone(o, untag_int(key), value) != 0:
        return 0
    status: int = py_obj_setitem(o, key, value)
    if status < 0 and py_err_occurred() == 0:
        _sequence_took_index(o, key)
        if py_err_occurred() == 0:
            py_raise_type_named_error(cstr("'"), o, cstr("' object does not support item assignment"))
    return status


@c_abi_export("py_obj_delete_subscript")
def py_obj_delete_subscript(o, key) -> int:
    status: int = py_obj_delitem(o, key)
    if status < 0 and py_err_occurred() == 0:
        # PySequence_DelItem says ``doesn't`` where PyObject_DelItem does not.
        indexed: int = _sequence_took_index(o, key)
        if py_err_occurred() == 0:
            if indexed != 0:
                py_raise_type_named_error(cstr("'"), o, cstr("' object doesn't support item deletion"))
            else:
                py_raise_type_named_error(cstr("'"), o, cstr("' object does not support item deletion"))
    return status


def _is_instance_tag(tag: int) -> int:
    if tag == PY_TYPE_INSTANCE:  # PY_TYPE_INSTANCE
        return 1
    if tag >= PY_TYPE_USER_CLASS_START:
        return 1
    return 0


def _method_type_call(args, nargs: int, nkwargs: int):
    """types.MethodType(function, instance): bind ``function`` to ``instance``."""
    if nkwargs != 0:
        py_raise_owned(py_exc_new(3, cstr("method() takes no keyword arguments")))
        return null()
    if nargs != 2:
        message = stack_alloc(64)
        prefix = cstr("method expected 2 arguments, got ")
        length: int = 0
        while load_i8(prefix, length) != 0:
            store_i8(message, length, load_i8(prefix, length))
            length = length + 1
        digits = stack_alloc(24)
        count: int = 0
        value: int = nargs
        if value == 0:
            store_i8(digits, 0, 48)
            count = 1
        while value > 0:
            store_i8(digits, count, 48 + value % 10)
            value = value // 10
            count = count + 1
        while count > 0:
            count = count - 1
            store_i8(message, length, load_i8(digits, count))
            length = length + 1
        store_i8(message, length, 0)
        py_raise_owned(py_exc_new(3, message))
        return null()
    # No allocation separates these reads from the bind call, which roots
    # its borrowed operands itself; the tuple keeps both alive meanwhile.
    function = py_tuple_get(args, 0)
    instance = py_tuple_get(args, 1)
    result = null()
    if ptr_eq(py_builtin_callable(function), global_load_ptr("py_True")) == 0:
        py_raise_owned(py_exc_new(3, cstr("first argument must be callable")))
    elif ptr_eq(instance, global_load_ptr("py_None")) != 0:
        py_raise_owned(py_exc_new(3, cstr("instance must not be None")))
    else:
        result = py_instance_bind_method(function, instance, cstr("method"))
    py_decref(instance)
    py_decref(function)
    return result


def _return_builtin_type(cls):
    if ptr_is_null(cls) != 0:
        return null()
    py_incref(cls)
    return cls


def _dispatch_call_method_with_args(method, self_obj, args, kwargs):
    if ptr_is_null(method) != 0:
        return py_runtime_error_if_unset(
            cstr("dispatch_call_method_with_args"),
            cstr("dispatch_call_method_with_args received NULL method"),
        )
    n: int = 0
    if ptr_is_null(args) == 0:
        n = py_tuple_len(args)
    if is_tagged_int(method) == 0:
        if load_i32(method, 8) == PY_TYPE_FUNC:  # PY_TYPE_FUNC
            full_args = py_tuple_new(n + 1)
            if ptr_is_null(full_args) != 0:
                return py_runtime_error_if_unset(
                    cstr("py_tuple_new"),
                    cstr("bound method call could not allocate its argument tuple"),
                )
            py_tuple_set_item(full_args, 0, self_obj)
            i: int = 0
            while i < n:
                item = py_tuple_get(args, i)
                py_tuple_set_item(full_args, i + 1, item)
                py_decref(item)
                i = i + 1
            out = py_func_call_kwargs(method, full_args, kwargs)
            if ptr_is_null(out) != 0:
                py_runtime_error_if_unset(
                    cstr("py_func_call_kwargs"),
                    cstr(
                        "bound function call returned NULL without setting an exception"
                    ),
                )
            py_decref(full_args)
            return out
    if n == 0:
        out = call_ptr1(method, self_obj)
        if ptr_is_null(out) != 0:
            py_runtime_error_if_unset(
                cstr("bound native method"),
                cstr("bound native method returned NULL without setting an exception"),
            )
        return out
    if n == 1:
        a0 = py_tuple_get(args, 0)
        out = call_ptr2(method, self_obj, a0)
        if ptr_is_null(out) != 0:
            py_runtime_error_if_unset(
                cstr("bound native method"),
                cstr("bound native method returned NULL without setting an exception"),
            )
        py_decref(a0)
        return out
    return py_runtime_error_if_unset(
        cstr("dispatch_call_method_with_args"),
        cstr("pcc-Python bound native method supports at most one argument"),
    )


def _slice_class():
    """The builtin slice class, borrowed: immortal, made once."""
    slot = global_addr("pcc_slice_cls")
    address: int = atomic_load_i64(slot, 0, "acquire")
    if address != 0:
        return int_to_ptr(address)
    made = py_class_new_builtin(cstr("slice"), null(), 0, null(), 0)
    if ptr_is_null(made) != 0:
        return null()
    # The first class published is every caller's; a builtin class is
    # immortal, so a losing one needs no release.
    address = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
    if address == 0:
        address = ptr_to_int(made)
    return int_to_ptr(address)


@c_abi_export("py_slice_type")
def py_slice_type():
    """The value of the name ``slice``: the class every slice is an instance
    of, as a NEW reference."""
    return _return_builtin_type(_slice_class())


def _slice_call(args, kwargs):
    """``slice(*args, **kwargs)`` through the class value: CPython's
    slice_new takes one to three positional arguments and no keywords."""
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if py_dict_len(kwargs) != 0:
            py_raise_owned(py_exc_new(3, cstr("slice() takes no keyword arguments")))
            return null()
    count: int = 0
    if ptr_is_null(args) == 0:
        count = py_tuple_len(args)
    if count > 3:
        return _builtin_arity_error(cstr("slice"), 3, count)
    if count < 1:
        py_raise_owned(py_exc_new(3, cstr("slice expected at least 1 argument, got 0")))
        return null()
    first = py_tuple_get(args, 0)
    if count == 1:
        made = py_slice_new(null(), first, null())
        py_decref(first)
        return made
    second = py_tuple_get(args, 1)
    third = null()
    if count == 3:
        third = py_tuple_get(args, 2)
    made = py_slice_new(first, second, third)
    py_decref(first)
    py_decref(second)
    if ptr_is_null(third) == 0:
        py_decref(third)
    return made


def _no_dict_setattr_error(o, type_name, name) -> int:
    """CPython's AttributeError for setting or deleting ``name`` on ``o``,
    whose type has no __dict__ for it."""
    message = stack_alloc(200)
    at: int = _cstr_append(message, 0, cstr("'"))
    at = _cstr_append(message, at, type_name)
    at = _cstr_append(message, at, cstr("' object has no attribute '"))
    if strlen(name) < 64:
        at = _cstr_append(message, at, name)
    at = _cstr_append(message, at, cstr("' and no __dict__ for setting new attributes"))
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(6, message))
    _attribute_error_context(o, name)
    return -1


def _builtin_attribute_store_error(o, name) -> int:
    """CPython's AttributeError for storing or deleting ``name`` on a
    builtin object with no __dict__: one of its type's methods is
    read-only, a data attribute is not writable (a member descriptor's,
    complex's and range's, is a "readonly attribute"), and any other name
    has nowhere to go."""
    type_name = _obj_type_name_cstr(o)
    existing = py_obj_getattr(o, name)
    if ptr_is_null(existing) != 0:
        py_clear_exception()
        return _no_dict_setattr_error(o, type_name, name)
    callable_flag = py_builtin_callable(existing)
    py_decref(existing)
    if (_type_of(o) == PY_TYPE_COMPLEX or strcmp(type_name, cstr("range")) == 0) and ptr_eq(
            callable_flag, global_load_ptr("py_True")) == 0:
        py_decref(callable_flag)
        py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
        return -1
    message = stack_alloc(200)
    at: int = 0
    if ptr_eq(callable_flag, global_load_ptr("py_True")) != 0:
        at = _cstr_append(message, at, cstr("'"))
        at = _cstr_append(message, at, type_name)
        at = _cstr_append(message, at, cstr("' object attribute '"))
        if strlen(name) < 64:
            at = _cstr_append(message, at, name)
        at = _cstr_append(message, at, cstr("' is read-only"))
    else:
        # bool's data attributes are int's descriptors, named after it.
        if _type_of(o) == PY_TYPE_BOOL:
            type_name = cstr("int")
        at = _cstr_append(message, at, cstr("attribute '"))
        if strlen(name) < 64:
            at = _cstr_append(message, at, name)
        at = _cstr_append(message, at, cstr("' of '"))
        at = _cstr_append(message, at, type_name)
        at = _cstr_append(message, at, cstr("' objects is not writable"))
    py_decref(callable_flag)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(6, message))
    return -1


def _slice_setattr_error(o, name) -> int:
    """A slice's start, stop and step are read-only members and it has no
    __dict__: CPython's AttributeError for setting or deleting ``name``."""
    if (strcmp(name, cstr("start")) == 0 or strcmp(name, cstr("stop")) == 0
            or strcmp(name, cstr("step")) == 0):
        py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
        return -1
    return _no_dict_setattr_error(o, cstr("slice"), name)


# py_iter's class slot of range (_RANGE_CLASS there).
_RANGE_CLASS_KIND = 8


def _builtin_instance_setattr_error(o, cls, name) -> int:
    """Setting or deleting an attribute of a builtin type's instance that
    has no __dict__ (a slice, a range or a lazy builtin iterator): its
    AttributeError, or 1 when ``o`` is not such an instance."""
    if ptr_eq(cls, global_load_ptr("pcc_slice_cls")) != 0:
        return _slice_setattr_error(o, name)
    kind: int = py_iter_adapter_class_kind(cls)
    if kind == _RANGE_CLASS_KIND:
        # range's start, stop and step are read-only, as slice's are.
        if (strcmp(name, cstr("start")) == 0 or strcmp(name, cstr("stop")) == 0
                or strcmp(name, cstr("step")) == 0):
            py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
            return -1
    if kind >= 0:
        return _no_dict_setattr_error(o, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), name)
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        if (ptr_eq(cls, global_load_ptr("pcc_type_cls_super")) != 0
                and _names_contain(cstr(" __thisclass__ __self__ __self_class__ "), name) != 0):
            py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
            return -1
        if py_dict_view_kind(o) >= 0:
            return _builtin_attribute_store_error(o, name)
    return 1


def _instance_store_status(o, name) -> int:
    """-1 after storing or deleting an attribute an instance has no place
    for, with CPython's AttributeError unless one is set."""
    if py_err_occurred() != 0:
        return -1
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    # CPython mentions the missing __dict__ only for a class that stores as
    # object does.
    if ((load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0
            and ptr_is_null(py_class_lookup(cls, cstr("__setattr__"))) != 0
            and ptr_is_null(py_class_lookup(cls, cstr("__delattr__"))) != 0):
        return _no_dict_setattr_error(o, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), name)
    return _raise_attribute_status(o, name)


@c_abi_export("py_slice_new")
def py_slice_new(start, stop, step):
    none = global_load_ptr("py_None")
    if ptr_is_null(start) != 0:
        start = none
    if ptr_is_null(stop) != 0:
        stop = none
    if ptr_is_null(step) != 0:
        step = none
    cls = _slice_class()
    if ptr_is_null(cls) != 0:
        return null()
    inst = py_instance_new(cls)
    if ptr_is_null(inst) != 0:
        return null()
    py_instance_setattr(inst, cstr("start"), start)
    py_instance_setattr(inst, cstr("stop"), stop)
    py_instance_setattr(inst, cstr("step"), step)
    return inst


@c_abi_export("py_obj_is_slice")
def py_obj_is_slice(o) -> int:
    # isinstance(x, slice): a slice is an instance of the lazily-created
    # pcc_slice_cls. 0 when no slice has been created yet.
    if ptr_is_null(o) != 0:
        return 0
    cls = global_load_ptr("pcc_slice_cls")
    if ptr_is_null(cls) != 0:
        return 0
    # py_isinstance does the instance-tag check + MRO walk (an instance may
    # carry a per-class tag at or above PY_TYPE_USER_CLASS_START, so don't
    # pre-filter on PY_TYPE_INSTANCE alone).
    return py_isinstance(o, cls)


def _set_kind_is(o, cls_tag: int) -> int:
    """Whether the set object ``o`` is a frozenset (``cls_tag`` -6) or a
    plain set (PY_TYPE_SET): the two share the set tag."""
    frozen: int = py_set_is_frozen(o)
    if cls_tag == -6:
        return frozen
    return 1 if frozen == 0 else 0


def _set_mutator_name(name) -> int:
    """1 for the set methods frozenset lacks."""
    if (strcmp(name, cstr("add")) == 0 or strcmp(name, cstr("remove")) == 0
            or strcmp(name, cstr("discard")) == 0 or strcmp(name, cstr("pop")) == 0
            or strcmp(name, cstr("clear")) == 0 or strcmp(name, cstr("update")) == 0
            or strcmp(name, cstr("intersection_update")) == 0
            or strcmp(name, cstr("difference_update")) == 0
            or strcmp(name, cstr("symmetric_difference_update")) == 0):
        return 1
    return 0


def _new_super_class():
    # Keep the operands in the order used by py_super_new. The proxy owns
    # these references even when an inherited descriptor hides their names.
    fields = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(fields, 0, cstr("__thisclass__"))
    store_ptr(fields, C_POINTER_SIZE, cstr("__self__"))
    store_ptr(fields, 2 * C_POINTER_SIZE, cstr("__self_class__"))
    cls = py_class_new_builtin(cstr("super"), null(), 0, fields, 3)
    if ptr_is_null(cls) == 0:
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_CLASS_SLOTS_ONLY, "relaxed")
    return cls


def _builtin_type_class_for_tag(tag: int):
    cls = null()
    # Synthetic tag for the first-class ``super`` type object. It is outside
    # the object-header tag enum because no native object carries this tag.
    if tag == -3:
        cls = global_load_ptr("pcc_type_cls_super")
        if ptr_is_null(cls) != 0:
            cls = _new_super_class()
            if ptr_is_null(cls) == 0:
                py_super_type_init(cls)
                global_store_ptr("pcc_type_cls_super", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_ELLIPSIS:
        cls = global_load_ptr("pcc_type_cls_ellipsis")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("ellipsis"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_ellipsis", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_NOTIMPLEMENTED:
        cls = global_load_ptr("pcc_type_cls_notimplemented")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("NotImplementedType"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_notimplemented", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_FUNC:
        cls = global_load_ptr("pcc_type_cls_function")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("function"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_function", cls)
        return _return_builtin_type(cls)
    if tag == -4:
        cls = global_load_ptr("pcc_type_cls_builtin_function")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("builtin_function_or_method"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_builtin_function", cls)
        return _return_builtin_type(cls)
    if tag == -5:
        cls = global_load_ptr("pcc_type_cls_method")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("method"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_method", cls)
        return _return_builtin_type(cls)
    if tag == -7:
        cls = global_load_ptr("pcc_type_cls_wrapper_descriptor")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("wrapper_descriptor"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_wrapper_descriptor", cls)
        return _return_builtin_type(cls)
    if tag == -8:
        cls = global_load_ptr("pcc_type_cls_method_wrapper")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("method-wrapper"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_method_wrapper", cls)
        return _return_builtin_type(cls)
    if tag == -9:
        cls = global_load_ptr("pcc_type_cls_method_descriptor")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("method_descriptor"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_method_descriptor", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_NONE:  # PY_TYPE_NONE
        cls = global_load_ptr("pcc_type_cls_none")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("NoneType"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_none", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_BOOL:  # PY_TYPE_BOOL
        cls = global_load_ptr("pcc_type_cls_bool")
        if ptr_is_null(cls) != 0:
            # bool's base is int: bool.__mro__ == (bool, int, object), so
            # issubclass(bool, int) and int's class attributes reach bool.
            int_cls = _builtin_type_class_for_tag(PY_TYPE_INT)
            if ptr_is_null(int_cls) != 0:
                return null()
            bases = stack_alloc(8)
            store_ptr(bases, 0, int_cls)
            cls = py_class_new_builtin(cstr("bool"), bases, 1, null(), 0)
            py_decref(int_cls)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_bool", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT:
        # Their namespaces carry the numeric members (py_number_members).
        return py_number_type_new(tag)
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        return py_str_type_new()
    if tag == PY_TYPE_LIST:  # PY_TYPE_LIST
        cls = global_load_ptr("pcc_type_cls_list")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("list"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_list", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_DICT:  # PY_TYPE_DICT
        cls = global_load_ptr("pcc_type_cls_dict")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("dict"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_dict", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
        return py_tuple_type_new()
    if tag == PY_TYPE_SET:  # PY_TYPE_SET
        cls = global_load_ptr("pcc_type_cls_set")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("set"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_set", cls)
        return _return_builtin_type(cls)
    if tag == -6:
        # frozenset: a set object with PY_FLAG_SET_FROZEN, so it has no tag
        # of its own; -6 names its class.
        cls = global_load_ptr("pcc_type_cls_frozenset")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("frozenset"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_frozenset", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        cls = global_load_ptr("pcc_type_cls_type")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("type"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_type", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_COMPLEX:
        # Its namespace carries the numeric members (py_number_members).
        return py_number_type_new(tag)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        # Their namespaces carry the text methods (py_bytes_members).
        return py_bytes_type_new(tag)
    if tag == PY_TYPE_MEMORYVIEW:  # PY_TYPE_MEMORYVIEW
        # Its namespace carries the members (py_memoryview_runtime).
        return py_number_type_new(tag)
    if tag == PY_TYPE_COROUTINE:  # PY_TYPE_COROUTINE
        return _return_builtin_type(py_coroutine_class())
    if tag == PY_TYPE_STATICMETHOD:
        cls = global_load_ptr("pcc_type_cls_staticmethod")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("staticmethod"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_staticmethod", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_CLASSMETHOD:
        cls = global_load_ptr("pcc_type_cls_classmethod")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("classmethod"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_classmethod", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_PROPERTY:
        cls = global_load_ptr("pcc_type_cls_property")
        if ptr_is_null(cls) != 0:
            cls = py_class_new_builtin(cstr("property"), null(), 0, null(), 0)
            if ptr_is_null(cls) == 0:
                global_store_ptr("pcc_type_cls_property", cls)
        return _return_builtin_type(cls)
    if tag == PY_TYPE_WEAKREF:
        return py_weakref_type()
    cls = global_load_ptr("pcc_type_cls_object")
    if ptr_is_null(cls) != 0:
        # The builtin object is the same immortal, stable root that terminates
        # every native class MRO. A fresh class named object splits identity.
        cls = py_subs_object_root()
        if ptr_is_null(cls) == 0:
            # Base object has no instance dictionary. Ordinary subclasses
            # receive independent flags from py_class_new and may have one.
            atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_CLASS_SLOTS_ONLY, "relaxed")
            global_store_ptr("pcc_type_cls_object", cls)
    return _return_builtin_type(cls)


def _cstr_after_last_dot(text):
    """The part of a C string after its last '.', or all of it."""
    start: int = 0
    index: int = 0
    while load_i8(text, index) != 0:
        if load_i8(text, index) == 46:  # '.'
            start = index + 1
        index += 1
    return ptr_add(text, start)


def _iter_kind(o) -> int:
    """Which builtin iterator class an iterator (PY_TYPE_ITER) or generator
    object is an instance of, for type() and its __name__: 0 list_iterator,
    1 tuple_iterator, 2 str_ascii_iterator, 3 str_iterator, 4
    bytes_iterator, 5 bytearray_iterator, 6 memory_iterator, 7
    dict_keyiterator, 8 set_iterator, 9 callable_iterator, 10 iterator (the
    sequence protocol), 11 generator, 12 dict_valueiterator, 13
    dict_itemiterator, 14 dict_reversevalueiterator, 15
    dict_reverseitemiterator."""
    if _type_of(o) == PY_TYPE_GEN:
        return 11
    if load_i64(o, 24) < 0:  # iter(callable, sentinel)
        return 9
    flags: int = atomic_load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, "relaxed")
    if (flags & PY_FLAG_ITER_DICT) != 0:
        mode: int = load_i64(o, 56)  # py_iter's py_dict_entries_iter
        return 7 if mode == 4 else 12 + mode
    if (flags & PY_FLAG_ITER_SET) != 0:
        return 8
    seq = pcc_gc_load_ptr(o, ptr_add(o, 16))
    if ptr_is_null(seq) != 0 or is_tagged_int(seq) != 0:
        # An exhausted sequence-protocol iterator lets go of its sequence.
        return 10
    seq_tag: int = load_i32(seq, 8)
    if seq_tag == PY_TYPE_LIST:
        return 0
    if seq_tag == PY_TYPE_TUPLE:
        return 1
    if seq_tag == PY_TYPE_STR:
        # CPython keeps a separate iterator class for an ASCII string.
        if py_str_byte_len(seq) == py_str_len(seq):
            return 2
        return 3
    if seq_tag == PY_TYPE_BYTES:
        return 4
    if seq_tag == PY_TYPE_BYTEARRAY:
        return 5
    if seq_tag == PY_TYPE_MEMORYVIEW:
        return 6
    return 10


def _iter_kind_name(kind: int):
    if kind == 0:
        return cstr("list_iterator")
    if kind == 1:
        return cstr("tuple_iterator")
    if kind == 2:
        return cstr("str_ascii_iterator")
    if kind == 3:
        return cstr("str_iterator")
    if kind == 4:
        return cstr("bytes_iterator")
    if kind == 5:
        return cstr("bytearray_iterator")
    if kind == 6:
        return cstr("memory_iterator")
    if kind == 7:
        return cstr("dict_keyiterator")
    if kind == 8:
        return cstr("set_iterator")
    if kind == 9:
        return cstr("callable_iterator")
    if kind == 11:
        return cstr("generator")
    if kind == 12:
        return cstr("dict_valueiterator")
    if kind == 13:
        return cstr("dict_itemiterator")
    if kind == 14:
        return cstr("dict_reversevalueiterator")
    if kind == 15:
        return cstr("dict_reverseitemiterator")
    return cstr("iterator")


def _iter_type_class(o):
    """``type(o)`` for an iterator or generator object, a new reference."""
    kind: int = _iter_kind(o)
    classes = global_addr("pcc_type_cls_iterators")
    address: int = atomic_load_i64(classes, kind * 8, "acquire")
    if address == 0:
        made = py_class_new_builtin(_iter_kind_name(kind), null(), 0, null(), 0)
        if ptr_is_null(made) != 0:
            return null()
        if py_iter_class_add_members(made, 3 if kind == 11 else 1) != 0:
            return null()
        # memory_iterator, callable_iterator and generator have none.
        if kind != 6 and kind != 9 and kind != 11 and py_iter_class_add_hint(made) != 0:
            return null()
        # The first class published is every caller's; a builtin class is
        # immortal, so a losing one needs no release.
        address = atomic_cas_i64(classes, kind * 8, 0, ptr_to_int(made), "acq_rel", "acquire")
        if address == 0:
            address = ptr_to_int(made)
    return _return_builtin_type(int_to_ptr(address))


# The classes of files by py_file_type_kind: the ``_io`` module's once it has
# been imported, else plain classes of these names made on first use.
define_global_null_ptr_array("pcc_file_classes", 5)
define_global_ptr_null("pcc_file_no_fileno_definition")


@c_abi_export("py_file_publish_no_fileno")
def py_file_publish_no_fileno(function) -> int:
    """Keep the compiled definition, never a borrowed function or receiver."""
    definition = py_func_definition(function)
    atomic_store_i64(global_addr("pcc_file_no_fileno_definition"), 0, ptr_to_int(definition), "release")
    return 0


@c_abi_export("py_input_fileno")
def py_input_fileno(method):
    """Call the selected fileno in input's protected terminal probe.

    The default method raises UnsupportedOperation unconditionally. Here
    and only here that has the same result as a nonmatching descriptor.
    The probe compares against fd 0 or 1 and never exposes this value.
    """
    definition = int_to_ptr(atomic_load_i64(global_addr("pcc_file_no_fileno_definition"), 0, "acquire"))
    if ptr_is_null(definition) == 0:
        function = py_bound_method_function(method)
        if ptr_is_null(function) == 0:
            known: int = ptr_eq(py_func_definition(function), definition)
            py_decref(function)
            if known != 0:
                return py_int_from_i64(-1)
    args = py_tuple_new(0)
    if ptr_is_null(args) != 0:
        return null()
    result = py_obj_call(method, args, null())
    py_decref(args)
    return result


def _file_class_name(kind: int):
    if kind == 1:
        return cstr("BufferedReader")
    if kind == 2:
        return cstr("BufferedWriter")
    if kind == 3:
        return cstr("BufferedRandom")
    if kind == 4:
        return cstr("FileIO")
    return cstr("TextIOWrapper")


def _file_class(kind: int):
    """BORROW the immortal class of files of a py_file_type_kind."""
    slot = ptr_add(global_addr("pcc_file_classes"), kind * 8)
    cls = int_to_ptr(atomic_load_i64(slot, 0, "acquire"))
    if ptr_is_null(cls) == 0:
        return cls
    cls = py_class_new_builtin(_file_class_name(kind), null(), 0, null(), 0)
    if ptr_is_null(cls) != 0:
        return null()
    module = py_str_new(cstr("_io"), 3)
    if ptr_is_null(module) == 0:
        py_class_setattr_raw(cls, cstr("__module__"), module)
        py_decref(module)
    # Two threads can make two of them; every caller gets the first published.
    other: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(cls), "acq_rel", "acquire")
    return cls if other == 0 else int_to_ptr(other)


@c_abi_export("py_file_type_class")
def py_file_type_class(kind: int):
    """The class of files of a py_file_type_kind: ``type(f)``."""
    return _return_builtin_type(_file_class(kind))


@c_abi_export("py_file_publish_class")
def py_file_publish_class(kind: int, cls) -> int:
    """Make a class of the ``_io`` module the class of the runtime's files of
    this kind. Like a builtin class it lasts for the whole run from then on."""
    if kind < 0 or kind > 4 or ptr_is_null(cls) != 0:
        return -1
    py_incref(cls)
    atomic_store_i64(ptr_add(global_addr("pcc_file_classes"), kind * 8), 0, ptr_to_int(cls), "release")
    return 0


def _file_class_derives(kind: int, cls) -> int:
    """Whether the class of files of this kind is ``cls`` or derives from it."""
    own = _file_class(kind)
    if ptr_is_null(own) != 0:
        return 0
    return _class_derives(own, cls)


def _class_derives(own, cls) -> int:
    if ptr_eq(own, cls) != 0:
        return 1
    count: int = load_i32(own, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(own, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        if ptr_eq(pcc_gc_load_ptr(own, ptr_add(mro, index * 8)), cls) != 0:
            return 1
        index = index + 1
    return 0


@c_abi_export("py_type_builtin")
def py_type_builtin(o):
    if ptr_is_null(o) != 0:
        return _builtin_type_class_for_tag(0)
    if is_tagged_int(o) != 0:
        return _builtin_type_class_for_tag(2)
    tag: int = _type_of(o)
    if tag == PY_TYPE_EXC:  # PY_TYPE_EXC
        cls = pcc_gc_load_ptr(o, ptr_add(o, 16))
        if ptr_is_null(cls) == 0:
            py_incref(cls)
            return cls
    # Check the extension registry before the broad user-instance tag
    # range. A descriptor keeps its declaring class at +16.
    if tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(tag) != 0:
        cls = pcc_capi_cext_type_for_object(o)
        py_incref(cls)
        return cls
    if _is_instance_tag(tag) != 0:
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls) == 0:
            py_incref(cls)
            return cls
    if tag == PY_TYPE_FILE:
        return py_file_type_class(py_file_type_kind(o))
    if tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        return _iter_type_class(o)
    if tag == PY_TYPE_CLASS:
        # A class made by a metaclass is an instance of it.
        metaclass = py_class_metaclass(o)
        if ptr_is_null(metaclass) == 0:
            return metaclass
    if tag == PY_TYPE_FUNC:
        return _builtin_type_class_for_tag(_func_type_tag(o))
    if (tag == PY_TYPE_NONE and ptr_eq(o, global_load_ptr("py_None")) == 0
            and pcc_capi_is_type_object_value(o) != 0):
        # A C extension type object: its metatype, or type itself. A pcc
        # metaclass's type object stands for the metaclass.
        meta = pcc_capi_type(o)
        if ptr_is_null(meta) == 0 and ptr_eq(meta, global_addr("PyType_Type")) == 0:
            meta_class = pcc_capi_type_to_class(meta)
            if ptr_is_null(meta_class) == 0:
                return meta_class
            py_incref(meta)
            return meta
        return _builtin_type_class_for_tag(PY_TYPE_CLASS)
    if tag == PY_TYPE_SET and py_set_is_frozen(o) != 0:
        return _builtin_type_class_for_tag(-6)
    if _is_sync_tag(tag) != 0:
        cls = py_threading_class_of(o)
        if ptr_is_null(cls) == 0:
            return cls
    return _builtin_type_class_for_tag(tag)


def _is_sync_tag(tag: int) -> int:
    if (tag == PY_TYPE_THREAD_LOCK or tag == PY_TYPE_THREAD_RLOCK or tag == PY_TYPE_THREAD_EVENT
            or tag == PY_TYPE_THREAD_CONDITION or tag == PY_TYPE_THREAD_SEMAPHORE):
        return 1
    return 0


@c_abi_export("py_builtin_type_for_tag")
def py_builtin_type_for_tag(tag: int):
    return _builtin_type_class_for_tag(tag)


@c_abi_export("py_builtin_type_class_tag")
def py_builtin_type_class_tag(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return -2
    if ptr_eq(value, global_load_ptr("pcc_type_cls_super")) != 0:
        return -3
    if ptr_eq(value, global_load_ptr("pcc_type_cls_ellipsis")) != 0:
        return PY_TYPE_ELLIPSIS
    if ptr_eq(value, global_load_ptr("pcc_type_cls_notimplemented")) != 0:
        return PY_TYPE_NOTIMPLEMENTED
    if ptr_eq(value, global_load_ptr("pcc_type_cls_function")) != 0:
        return PY_TYPE_FUNC
    if ptr_eq(value, global_load_ptr("pcc_type_cls_builtin_function")) != 0:
        return -4
    if ptr_eq(value, global_load_ptr("pcc_type_cls_method")) != 0:
        return -5
    if ptr_eq(value, global_load_ptr("pcc_type_cls_wrapper_descriptor")) != 0:
        return -7
    if ptr_eq(value, global_load_ptr("pcc_type_cls_method_wrapper")) != 0:
        return -8
    if ptr_eq(value, global_load_ptr("pcc_type_cls_method_descriptor")) != 0:
        return -9
    if ptr_eq(value, global_load_ptr("pcc_type_cls_none")) != 0:
        return PY_TYPE_NONE
    if ptr_eq(value, global_load_ptr("pcc_type_cls_bool")) != 0:
        return PY_TYPE_BOOL
    if ptr_eq(value, global_load_ptr("pcc_type_cls_int")) != 0:
        return PY_TYPE_INT
    if ptr_eq(value, global_load_ptr("pcc_type_cls_float")) != 0:
        return PY_TYPE_FLOAT
    if ptr_eq(value, global_load_ptr("pcc_type_cls_str")) != 0:
        return PY_TYPE_STR
    if ptr_eq(value, global_load_ptr("pcc_type_cls_list")) != 0:
        return PY_TYPE_LIST
    if ptr_eq(value, global_load_ptr("pcc_type_cls_dict")) != 0:
        return PY_TYPE_DICT
    if ptr_eq(value, global_load_ptr("pcc_type_cls_tuple")) != 0:
        return PY_TYPE_TUPLE
    if ptr_eq(value, global_load_ptr("pcc_type_cls_set")) != 0:
        return PY_TYPE_SET
    if ptr_eq(value, global_load_ptr("pcc_type_cls_frozenset")) != 0:
        return -6
    if ptr_eq(value, global_load_ptr("pcc_type_cls_type")) != 0:
        return PY_TYPE_CLASS
    if ptr_eq(value, global_load_ptr("pcc_type_cls_complex")) != 0:
        return PY_TYPE_COMPLEX
    if ptr_eq(value, global_load_ptr("pcc_type_cls_bytes")) != 0:
        return PY_TYPE_BYTES
    if ptr_eq(value, global_load_ptr("pcc_type_cls_bytearray")) != 0:
        return PY_TYPE_BYTEARRAY
    if ptr_eq(value, global_load_ptr("pcc_type_cls_memoryview")) != 0:
        return PY_TYPE_MEMORYVIEW
    if ptr_eq(value, global_load_ptr("pcc_type_cls_staticmethod")) != 0:
        return PY_TYPE_STATICMETHOD
    if ptr_eq(value, global_load_ptr("pcc_type_cls_classmethod")) != 0:
        return PY_TYPE_CLASSMETHOD
    if ptr_eq(value, global_load_ptr("pcc_type_cls_property")) != 0:
        return PY_TYPE_PROPERTY
    if ptr_eq(value, global_load_ptr("pcc_weakref_type_class")) != 0:
        return PY_TYPE_WEAKREF
    if ptr_eq(value, global_load_ptr("py_object_root_cache")) != 0:
        return -1
    return -2


def _cstr_append(buf, at: int, text) -> int:
    """Copy a NUL-terminated cstr into ``buf`` at ``at``; return the new end."""
    pos: int = at
    index: int = 0
    while True:
        ch: int = load_i8(text, index)
        if ch == 0:
            return pos
        store_i8(buf, pos, ch)
        pos = pos + 1
        index = index + 1


def _raise_module_attribute_error(module, attr):
    """module_getattro's wording: "module 'm' has no attribute 'x'", or
    "module has no attribute 'x'" when ``__name__`` is not a str."""
    # The namespace itself: a lookup through getattr could fail again and
    # come back here.
    name = null()
    namespace = pcc_gc_load_ptr(module, ptr_add(module, PYINSTANCEOBJECT_FIELDS_OFFSET))
    key = py_str_new(cstr("__name__"), 8)
    if ptr_is_null(namespace) == 0 and ptr_is_null(key) == 0:
        name = py_dict_get(namespace, key)
    if ptr_is_null(key) == 0:
        py_decref(key)
    if ptr_is_null(name):
        py_clear_exception()
    elif is_tagged_int(name) != 0 or load_i32(name, 8) != PY_TYPE_STR:
        py_decref(name)
        name = null()
    shown = cstr("")
    if ptr_is_null(name) == 0:
        shown = py_str_utf8(name)
    buf = malloc(strlen(shown) + strlen(attr) + 40)
    if ptr_is_null(buf) != 0:
        if ptr_is_null(name) == 0:
            py_decref(name)
        py_raise_owned(py_exc_new(6, attr))
        return null()
    pos: int = _cstr_append(buf, 0, cstr("module "))
    if ptr_is_null(name) == 0:
        pos = _cstr_append(buf, pos, cstr("'"))
        pos = _cstr_append(buf, pos, shown)
        pos = _cstr_append(buf, pos, cstr("' "))
        py_decref(name)
    pos = _cstr_append(buf, pos, cstr("has no attribute '"))
    pos = _cstr_append(buf, pos, attr)
    pos = _cstr_append(buf, pos, cstr("'"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(6, buf))  # PY_EXC_ATTRIBUTEERROR
    free(buf)
    return null()


# The pending AttributeError; the object and the looked up name's str.
define_global_i32("pcc_attribute_context_owned_map", 1)
define_global_i32("pcc_attribute_context_borrowed_map", -2)


@c_abi_export("pcc_attribute_error_context")
def _attribute_error_context(o, name) -> None:
    """Give a pending AttributeError of the failed lookup ``o.name`` its
    ``name`` and ``obj``, unless something set one of them: CPython's
    _PyObject_SetAttributeErrorContext."""
    error = py_current_exception()
    if ptr_is_null(error) != 0 or ptr_is_null(o) != 0 or ptr_is_null(name) != 0:
        return
    kind = py_exc_builtin_class(6)  # PY_EXC_ATTRIBUTEERROR
    if ptr_is_null(kind) != 0 or py_exc_matches(error, kind) == 0:
        return
    state = py_exc_state(error)
    if ptr_is_null(state) == 0:
        members = py_exc_members(state, 0)
        if ptr_is_null(members) == 0:
            count: int = py_dict_len(members)
            py_decref(members)
            if count != 0:
                return
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, o)
    store_ptr(borrowed, C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_attribute_context_borrowed_map"), borrowed)
    pending = stack_alloc(C_POINTER_SIZE)
    store_ptr(pending, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_attribute_context_owned_map"), pending)
    # Storing a member asks for a pending exception, which it must not see.
    py_tls_exc_swap_slot(pending)
    owned: int = 0
    text = pcc_cached_name_key(name)
    if ptr_is_null(text) != 0:
        text = py_str_new(name, strlen(name))
        owned = 1
    store_ptr(borrowed, C_POINTER_SIZE, text)
    status: int = -1
    if ptr_is_null(text) == 0:
        status = py_exc_state_setattr(load_ptr(pending, 0), cstr("name"), text)
        if status == 0:
            status = py_exc_state_setattr(load_ptr(pending, 0), cstr("obj"), load_ptr(borrowed, 0))
        if owned != 0:
            py_decref(load_ptr(borrowed, C_POINTER_SIZE))
    if status != 0:
        py_clear_exception()
    py_tls_exc_swap_slot(pending)
    pcc_gc_frame_leave(pending)
    pcc_gc_frame_leave(borrowed)


def _raise_attribute_error(o, name):
    """Raise the AttributeError of a lookup that found nothing, unless an
    exception is pending; NULL."""
    if py_err_occurred() == 0:
        _raise_attribute_text(o, name)
        _attribute_error_context(o, name)
    return null()


def _raise_attribute_text(o, name):
    """Raise CPython's ``'<type>' object has no attribute '<name>'``.

    The message used to be the bare attribute name. That is a real diagnostic
    defect and not only a cosmetic one: ``str(exc)`` was a single word, so any
    caller doing ``raise SomeError(str(exc))`` reported a missing
    ``.returncode`` as just "returncode", with no hint that the failure was an
    attribute miss at all -- which is exactly how a self-host link failure got
    chased through the linker for a long time before anyone read it as an
    AttributeError.

    ``py_exc_alloc`` copies the cstr into a str object, so the scratch buffer
    is released immediately after.
    """
    attr = name
    if ptr_is_null(attr) != 0:
        attr = cstr("?")
    is_class: int = 0
    if ptr_is_null(o) == 0 and is_tagged_int(o) == 0:
        if load_i32(o, 8) == PY_TYPE_CLASS:
            is_class = 1
        elif load_i32(o, 8) == PY_TYPE_NONE and pcc_capi_is_type_object_value(o) != 0:
            is_class = 2
    if is_class != 0:
        # type_getattro's wording names the class itself, by its tp_name:
        # "type object 'C' has no attribute 'x'".
        class_name = null()
        if is_class == 1:
            class_name = load_ptr(o, PYCLASSOBJECT_NAME_OFFSET)
            if ptr_is_null(class_name) == 0:
                class_name = _library_c_type(o, class_name)
        else:
            class_name = load_ptr(o, 32)  # a C type's tp_name
        if ptr_is_null(class_name) == 0:
            class_buf = malloc(strlen(class_name) + strlen(attr) + 48)
            if ptr_is_null(class_buf) == 0:
                class_pos: int = _cstr_append(class_buf, 0, cstr("type object '"))
                class_pos = _cstr_append(class_buf, class_pos, class_name)
                class_pos = _cstr_append(class_buf, class_pos, cstr("' has no attribute '"))
                class_pos = _cstr_append(class_buf, class_pos, attr)
                class_pos = _cstr_append(class_buf, class_pos, cstr("'"))
                store_i8(class_buf, class_pos, 0)
                py_raise_owned(py_exc_new(6, class_buf))  # PY_EXC_ATTRIBUTEERROR
                free(class_buf)
                return null()
    if (ptr_is_null(o) == 0 and is_tagged_int(o) == 0
            and _is_instance_tag(load_i32(o, 8)) != 0
            and ptr_eq(pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)),
                       int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire")))):
        return _raise_module_attribute_error(o, attr)
    type_name = cstr("object")
    if ptr_is_null(o) == 0:
        type_name = cstr("int")
        if is_tagged_int(o) == 0:
            type_name = _obj_type_name_cstr(o)
            if ptr_is_null(type_name) != 0:
                type_name = cstr("object")
    total: int = strlen(type_name) + strlen(attr) + 32
    buf = malloc(total)
    if ptr_is_null(buf) != 0:
        # Out of memory while formatting: the bare name still identifies it.
        py_raise_owned(py_exc_new(6, attr))  # PY_EXC_ATTRIBUTEERROR
        return null()
    pos: int = _cstr_append(buf, 0, cstr("'"))
    pos = _cstr_append(buf, pos, type_name)
    pos = _cstr_append(buf, pos, cstr("' object has no attribute '"))
    pos = _cstr_append(buf, pos, attr)
    pos = _cstr_append(buf, pos, cstr("'"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(6, buf))  # PY_EXC_ATTRIBUTEERROR
    free(buf)
    return null()


@c_abi_export("py_hash_key_error")
def py_hash_key_error(key, dict_key: int) -> None:
    """Name the container in a failed key hash, as CPython 3.15 does.

    set_unhashable_type and dict_unhashable_type replace a pending exact
    TypeError with "cannot use '<type>' as a set element (<error>)", or
    "as a dict key"; any other exception, a TypeError subclass included,
    passes through unchanged. Call it right after the hash failed.
    """
    if py_err_occurred() == 0:
        return
    error = py_current_exception()
    if py_exc_is_exactly(error, py_exc_builtin_class(3)) == 0:  # TypeError
        return
    type_name = _obj_type_name_cstr(key)
    py_incref(error)
    py_clear_exception()
    text = py_obj_str(error)
    if ptr_is_null(text) != 0:
        # str() of a builtin TypeError failed (out of memory): keep that
        # failure, which is already pending.
        py_decref(error)
        return
    detail = py_str_utf8(text)
    where = cstr("' as a set element (")
    if dict_key != 0:
        where = cstr("' as a dict key (")
    buf = malloc(strlen(type_name) + strlen(detail) + strlen(where) + 16)
    if ptr_is_null(buf) != 0:
        py_decref(text)
        py_raise_owned(error)
        return
    pos: int = _cstr_append(buf, 0, cstr("cannot use '"))
    pos = _cstr_append(buf, pos, type_name)
    pos = _cstr_append(buf, pos, where)
    pos = _cstr_append(buf, pos, detail)
    pos = _cstr_append(buf, pos, cstr(")"))
    store_i8(buf, pos, 0)
    py_decref(text)
    py_decref(error)
    py_raise_owned(py_exc_new(3, buf))  # TypeError
    free(buf)


def _raise_attribute_status(o, name) -> int:
    _raise_attribute_error(o, name)
    return -1


def _cstr_is_dunder_enter(s) -> int:
    # "__enter__" — 9 bytes, compared explicitly like the other dunder probes
    # in this module (no strcmp on the port tier).
    if strlen(s) != 9:
        return 0
    if load_i8(s, 0) != 95 or load_i8(s, 1) != 95:
        return 0
    if load_i8(s, 2) != 101 or load_i8(s, 3) != 110:
        return 0
    if load_i8(s, 4) != 116 or load_i8(s, 5) != 101:
        return 0
    if load_i8(s, 6) != 114:
        return 0
    if load_i8(s, 7) != 95 or load_i8(s, 8) != 95:
        return 0
    return 1


def _cstr_is_dunder_exit(s) -> int:
    # "__exit__" — 8 bytes.
    if strlen(s) != 8:
        return 0
    if load_i8(s, 0) != 95 or load_i8(s, 1) != 95:
        return 0
    if load_i8(s, 2) != 101 or load_i8(s, 3) != 120:
        return 0
    if load_i8(s, 4) != 105 or load_i8(s, 5) != 116:
        return 0
    if load_i8(s, 6) != 95 or load_i8(s, 7) != 95:
        return 0
    return 1


def _cstr_is_acquire(s) -> int:
    # "acquire" — 7 bytes.
    if strlen(s) != 7:
        return 0
    if load_i8(s, 0) != 97 or load_i8(s, 1) != 99:
        return 0
    if load_i8(s, 2) != 113 or load_i8(s, 3) != 117:
        return 0
    if load_i8(s, 4) != 105 or load_i8(s, 5) != 114:
        return 0
    if load_i8(s, 6) != 101:
        return 0
    return 1


def _cstr_is_release(s) -> int:
    # "release" — 7 bytes.
    if strlen(s) != 7:
        return 0
    if load_i8(s, 0) != 114 or load_i8(s, 1) != 101:
        return 0
    if load_i8(s, 2) != 108 or load_i8(s, 3) != 101:
        return 0
    if load_i8(s, 4) != 97 or load_i8(s, 5) != 115:
        return 0
    if load_i8(s, 6) != 101:
        return 0
    return 1


def _py_lock_acquire_entry(captures, args):
    # acquire(blocking=True, timeout=-1): the signature binder supplies both.
    lock = py_tuple_get(captures, 0)
    if ptr_is_null(lock) != 0:
        return null()
    blocking = py_tuple_get(args, 0)
    timeout = py_tuple_get(args, 1)
    rc: int = py_threading_lock_acquire_args(lock, blocking, timeout)
    py_decref(timeout)
    py_decref(blocking)
    py_decref(lock)
    return _py_sync_rc_bool(rc)


def _py_lock_release_rc(lock) -> int:
    if load_i32(lock, 8) == PY_TYPE_THREAD_RLOCK:
        return py_threading_rlock_release(lock)
    return py_threading_lock_release(lock)


def _py_lock_release_entry(captures, args):
    lock = py_tuple_get(captures, 0)
    if ptr_is_null(lock) != 0:
        return null()
    rc: int = _py_lock_release_rc(lock)
    py_decref(lock)
    if rc != 0:
        return _py_sync_rc_bool(-1)
    return global_load_ptr("py_None")


def _py_lock_locked_entry(captures, args):
    lock = py_tuple_get(captures, 0)
    if ptr_is_null(lock) != 0:
        return null()
    held: int = py_threading_lock_locked(lock)
    py_decref(lock)
    if held < 0:
        py_raise_owned(py_exc_new(7, cstr("lock state is unavailable")))
        return null()
    if held != 0:
        return global_load_ptr("py_True")
    return global_load_ptr("py_False")


def _py_lock_method_bound(o, which: int):
    # `lock.acquire()` / `lock.release()` / `lock.locked()` on a dynamically
    # typed lock, the sibling of the `__enter__`/`__exit__` case below:
    # `freeze()` walks `self._locks` and calls `acquire()` on each element,
    # which the static lowering cannot type.
    # Every allocation below may run a collection; the one collector never
    # moves the receiver, the captures or the method meanwhile.
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, o)
    if which == 0:
        wrapped = _py_sync_signature_captures(
            captures, 2, cstr("blocking"), 8, global_load_ptr("py_True"),
            cstr("timeout"), 7, py_int_from_i64(-1),
        )
        py_decref(captures)
        captures = wrapped
        if ptr_is_null(captures):
            return null()
    if which == 2:
        fn = py_func_new_bound(_py_lock_locked_entry, captures, cstr("locked"), o)
    elif which != 0:
        fn = py_func_new_bound(_py_lock_release_entry, captures, cstr("release"), o)
    else:
        fn = py_func_new_bound(_py_lock_acquire_entry, captures, cstr("acquire"), o)
    py_decref(captures)
    return fn


@c_abi_export("py_lock_context_enter")
def _py_lock_context_enter(lock):
    """``lock.__enter__()`` of a native lock; the caller holds ``lock``."""
    rc: int = 0
    if load_i32(lock, 8) == PY_TYPE_THREAD_RLOCK:
        rc = py_threading_rlock_acquire(lock)
    else:
        rc = py_threading_lock_acquire(lock)
    return _py_sync_rc_bool(-1 if rc != 0 else 0)


@c_abi_export("py_lock_context_exit")
def _py_lock_context_exit(lock):
    """``lock.__exit__(...)`` of a native lock; the caller holds ``lock``."""
    if _py_lock_release_rc(lock) != 0:
        return _py_sync_rc_bool(-1)
    return global_load_ptr("py_None")


def _py_lock_enter_entry(captures, args):
    lock = py_tuple_get(captures, 0)
    if ptr_is_null(lock) != 0:
        return null()
    result = _py_lock_context_enter(lock)
    py_decref(lock)
    return result


def _py_lock_exit_entry(captures, args):
    lock = py_tuple_get(captures, 0)
    if ptr_is_null(lock) != 0:
        return null()
    result = _py_lock_context_exit(lock)
    py_decref(lock)
    return result


# ``threading`` Semaphore / Event / Condition methods on a dynamically typed
# receiver.  The static lowering (native_threading) covers a receiver whose
# type is proven; one that arrives as a plain parameter reached this getattr
# and raised AttributeError.  Results follow that lowering: return code 0 is
# True, a positive code (a wait that did not complete) is False, and a
# negative code is a failed primitive.

_SYNC_ACQUIRE = 0
_SYNC_RELEASE = 1
_SYNC_ENTER = 2
_SYNC_EXIT = 3
_SYNC_SET = 4
_SYNC_CLEAR = 5
_SYNC_IS_SET = 6
_SYNC_WAIT = 7
_SYNC_NOTIFY = 8
_SYNC_NOTIFY_ALL = 9
_SYNC_LOCKED = 10
_SYNC_WAIT_FOR = 11
_SYNC_START = 12
_SYNC_JOIN = 13
_SYNC_IS_ALIVE = 14


def _py_sync_rc_bool(rc: int):
    if rc < 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(7, cstr("threading primitive failed")))
        return null()
    if rc == 0:
        return global_load_ptr("py_True")
    return global_load_ptr("py_False")


def _py_sync_invoke(o, op: int):
    tag: int = load_i32(o, 8)
    none = global_load_ptr("py_None")
    if tag == PY_TYPE_THREAD:
        if op == _SYNC_START:
            if py_threading_thread_start(o) != 0:
                return null()
            return none
        if py_threading_thread_is_alive(o) != 0:
            return global_load_ptr("py_True")
        return global_load_ptr("py_False")
    if tag == PY_TYPE_THREAD_SEMAPHORE:
        if op == _SYNC_ACQUIRE:
            return _py_sync_rc_bool(py_threading_semaphore_acquire(o))
        if op == _SYNC_ENTER:
            return _py_sync_rc_bool(py_threading_semaphore_acquire(o))
        if py_threading_semaphore_release(o) != 0:
            return _py_sync_rc_bool(-1)
        return none
    if tag == PY_TYPE_THREAD_EVENT:
        if op == _SYNC_SET:
            py_threading_event_set(o)
            return none
        if op == _SYNC_CLEAR:
            py_threading_event_clear(o)
            return none
        if op == _SYNC_IS_SET:
            if py_threading_event_is_set(o) != 0:
                return global_load_ptr("py_True")
            return global_load_ptr("py_False")
        return _py_sync_rc_bool(py_threading_event_wait(o))
    if op == _SYNC_ENTER:
        return _py_sync_rc_bool(py_threading_condition_acquire(o))
    if op == _SYNC_WAIT:
        return _py_sync_rc_bool(py_threading_condition_wait(o))
    if op == _SYNC_LOCKED:
        held: int = py_threading_condition_locked(o)
        if held < 0:
            return _py_sync_rc_bool(-1)
        return global_load_ptr("py_True") if held != 0 else global_load_ptr("py_False")
    if op == _SYNC_NOTIFY_ALL:
        if ptr_is_null(_py_sync_rc_bool(py_threading_condition_notify_all(o))):
            return null()
        return none
    if py_threading_condition_release(o) != 0:
        return _py_sync_rc_bool(-1)
    return none


def _py_sync_captured(captures):
    return py_tuple_get(captures, 0)


def _py_sync_call_captured(captures, op: int):
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    result = _py_sync_invoke(o, op)
    py_decref(o)
    return result


def _py_sync_acquire_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_ACQUIRE)


def _py_sync_release_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_RELEASE)


def _py_sync_enter_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_ENTER)


def _py_sync_exit_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_EXIT)


def _py_sync_set_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_SET)


def _py_sync_clear_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_CLEAR)


def _py_sync_is_set_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_IS_SET)


def _py_semaphore_acquire_entry(captures, args):
    # Semaphore.acquire(blocking=True, timeout=None) and
    # Condition.acquire(blocking=True, timeout=-1): the signature binder
    # supplies both.
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    blocking = py_tuple_get(args, 0)
    timeout = py_tuple_get(args, 1)
    rc: int = 0
    if load_i32(o, 8) == PY_TYPE_THREAD_CONDITION:
        rc = py_threading_condition_acquire_args(o, blocking, timeout)
    else:
        rc = py_threading_semaphore_acquire_args(o, blocking, timeout)
    py_decref(timeout)
    py_decref(blocking)
    py_decref(o)
    return _py_sync_rc_bool(rc)


def _py_semaphore_release_entry(captures, args):
    # release(n=1)
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    count = py_tuple_get(args, 0)
    rc: int = py_threading_semaphore_release_args(o, count)
    py_decref(count)
    py_decref(o)
    if rc != 0:
        return _py_sync_rc_bool(-1)
    return global_load_ptr("py_None")


def _py_sync_wait_entry(captures, args):
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    timeout = py_tuple_get(args, 0)
    if load_i32(o, 8) == PY_TYPE_THREAD_CONDITION:
        result = _py_sync_rc_bool(py_threading_condition_wait_timeout(o, timeout))
    else:
        result = _py_sync_rc_bool(py_threading_event_wait_args(o, timeout))
    py_decref(timeout)
    py_decref(o)
    return result


def _py_thread_start_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_START)


def _py_thread_is_alive_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_IS_ALIVE)


def _py_thread_join_entry(captures, args):
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    timeout = py_tuple_get(args, 0)
    rc: int = py_threading_thread_join_args(o, timeout)
    py_decref(timeout)
    py_decref(o)
    if rc != 0:
        return null()
    return global_load_ptr("py_None")


def _py_sync_wait_for_entry(captures, args):
    # Condition.wait_for(predicate, timeout=None)
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    predicate = py_tuple_get(args, 0)
    timeout = py_tuple_get(args, 1)
    result = py_threading_condition_wait_for(o, predicate, timeout)
    py_decref(timeout)
    py_decref(predicate)
    py_decref(o)
    if ptr_is_null(result):
        return _py_sync_rc_bool(-1)
    return result


def _py_sync_notify_entry(captures, args):
    # Condition.notify(n=1)
    o = _py_sync_captured(captures)
    if ptr_is_null(o):
        return null()
    count = py_tuple_get(args, 0)
    rc: int = py_threading_condition_notify_args(o, count)
    py_decref(count)
    py_decref(o)
    if rc != 0:
        return _py_sync_rc_bool(-1)
    return global_load_ptr("py_None")


def _py_sync_locked_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_LOCKED)


def _py_sync_notify_all_entry(captures, args):
    return _py_sync_call_captured(captures, _SYNC_NOTIFY_ALL)


def _py_sync_signature_parameter(names, kinds, has_defaults, defaults, index: int, name, name_len: int, default) -> int:
    formal = py_str_new(name, name_len)
    if ptr_is_null(formal):
        return 0
    py_tuple_set_item(names, index, formal)
    py_tuple_set_item(kinds, index, py_int_from_i64(0))
    if ptr_is_null(default):
        py_tuple_set_item(has_defaults, index, global_load_ptr("py_False"))
        py_tuple_set_item(defaults, index, global_load_ptr("py_None"))
    else:
        py_tuple_set_item(has_defaults, index, global_load_ptr("py_True"))
        py_tuple_set_item(defaults, index, default)
    py_decref(formal)
    return 1


def _py_sync_signature_captures(captures, count: int, first, first_len: int, first_default, second, second_len: int, second_default):
    """``(captures, signature)`` for a bound sync method with ``count`` (1 or
    2) positional-or-keyword parameters; a NULL default is a required one.

    The ordinary native function signature binder then accepts keywords and
    passes the entry every parameter, defaults filled in; there is no
    threading-only kwargs transport. NULL on allocation failure.
    """
    names = py_tuple_new(count)
    kinds = py_tuple_new(count)
    has_defaults = py_tuple_new(count)
    defaults = py_tuple_new(count)
    signature = null()
    wrapper = null()
    if ptr_is_null(names) == 0 and ptr_is_null(kinds) == 0 and ptr_is_null(has_defaults) == 0 and ptr_is_null(defaults) == 0:
        complete: int = _py_sync_signature_parameter(
            names, kinds, has_defaults, defaults, 0, first, first_len, first_default
        )
        if complete != 0 and count > 1:
            complete = _py_sync_signature_parameter(
                names, kinds, has_defaults, defaults, 1, second, second_len, second_default
            )
        if complete != 0:
            signature = py_tuple_new(5)
            if ptr_is_null(signature) == 0:
                magic = py_str_new(cstr("__pcc_func_signature_v1__"), 25)
                if ptr_is_null(magic) == 0:
                    py_tuple_set_item(signature, 0, magic)
                    py_tuple_set_item(signature, 1, names)
                    py_tuple_set_item(signature, 2, kinds)
                    py_tuple_set_item(signature, 3, has_defaults)
                    py_tuple_set_item(signature, 4, defaults)
                    wrapper = py_tuple_new(2)
                    if ptr_is_null(wrapper) == 0:
                        py_tuple_set_item(wrapper, 0, captures)
                        py_tuple_set_item(wrapper, 1, signature)
                py_decref(magic)
    py_decref(signature)
    py_decref(defaults)
    py_decref(has_defaults)
    py_decref(kinds)
    py_decref(names)
    return wrapper


def _py_condition_wait_captures(captures):
    # wait(timeout=None) and Thread.join(timeout=None): one bound argument.
    return _py_sync_signature_captures(
        captures, 1, cstr("timeout"), 7, global_load_ptr("py_None"), null(), 0, null()
    )


def _py_sync_method_op(tag: int, name) -> int:
    if tag == PY_TYPE_THREAD:
        if strcmp(name, cstr("start")) == 0:
            return _SYNC_START
        if strcmp(name, cstr("join")) == 0:
            return _SYNC_JOIN
        if strcmp(name, cstr("is_alive")) == 0:
            return _SYNC_IS_ALIVE
        return -1
    if tag != PY_TYPE_THREAD_EVENT:
        if _cstr_is_dunder_enter(name) != 0:
            return _SYNC_ENTER
        if _cstr_is_dunder_exit(name) != 0:
            return _SYNC_EXIT
        if _cstr_is_acquire(name) != 0:
            return _SYNC_ACQUIRE
        if _cstr_is_release(name) != 0:
            return _SYNC_RELEASE
    if tag == PY_TYPE_THREAD_EVENT:
        if strcmp(name, cstr("set")) == 0:
            return _SYNC_SET
        if strcmp(name, cstr("clear")) == 0:
            return _SYNC_CLEAR
        if strcmp(name, cstr("is_set")) == 0:
            return _SYNC_IS_SET
    if tag != PY_TYPE_THREAD_SEMAPHORE and strcmp(name, cstr("wait")) == 0:
        return _SYNC_WAIT
    if tag == PY_TYPE_THREAD_CONDITION:
        # Same primitive as the static lowering's notify/notify_all.
        if strcmp(name, cstr("notify")) == 0:
            return _SYNC_NOTIFY
        if strcmp(name, cstr("notify_all")) == 0:
            return _SYNC_NOTIFY_ALL
        if strcmp(name, cstr("wait_for")) == 0:
            return _SYNC_WAIT_FOR
        if strcmp(name, cstr("locked")) == 0:
            return _SYNC_LOCKED
    return -1


def _py_sync_method_bound(o, tag: int, name):
    """The bound method for ``name`` on a sync primitive, NULL if none."""
    op: int = _py_sync_method_op(tag, name)
    if op < 0:
        return null()
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, o)
    # Methods with arguments bind them through a native signature, as
    # CPython's positional-or-keyword parameters with their defaults.
    semaphore_call: int = 0
    if tag == PY_TYPE_THREAD_SEMAPHORE and (op == _SYNC_ACQUIRE or op == _SYNC_RELEASE):
        semaphore_call = 1
    if tag == PY_TYPE_THREAD_CONDITION and op == _SYNC_ACQUIRE:
        semaphore_call = 1
    wrapped = null()
    wrap: int = 0
    if op == _SYNC_WAIT or op == _SYNC_JOIN:
        wrapped = _py_condition_wait_captures(captures)
        wrap = 1
    elif semaphore_call != 0 and op == _SYNC_ACQUIRE:
        no_timeout = global_load_ptr("py_None")
        if tag == PY_TYPE_THREAD_CONDITION:
            no_timeout = py_int_from_i64(-1)
        wrapped = _py_sync_signature_captures(
            captures, 2, cstr("blocking"), 8, global_load_ptr("py_True"),
            cstr("timeout"), 7, no_timeout,
        )
        wrap = 1
    elif op == _SYNC_WAIT_FOR:
        wrapped = _py_sync_signature_captures(
            captures, 2, cstr("predicate"), 9, null(),
            cstr("timeout"), 7, global_load_ptr("py_None"),
        )
        wrap = 1
    elif op == _SYNC_NOTIFY:
        wrapped = _py_sync_signature_captures(
            captures, 1, cstr("n"), 1, py_int_from_i64(1), null(), 0, null()
        )
        wrap = 1
    elif semaphore_call != 0:
        wrapped = _py_sync_signature_captures(
            captures, 1, cstr("n"), 1, py_int_from_i64(1), null(), 0, null()
        )
        wrap = 1
    if wrap != 0:
        py_decref(captures)
        captures = wrapped
        if ptr_is_null(captures):
            return null()
    # Each entry is named directly in the extern call: that is what lowers a
    # function to its code address (as a pcc argument it becomes an object).
    if op == _SYNC_ENTER:
        fn = py_func_new_bound(_py_sync_enter_entry, captures, cstr("__enter__"), o)
    elif op == _SYNC_EXIT:
        fn = py_func_new_bound(_py_sync_exit_entry, captures, cstr("__exit__"), o)
    elif op == _SYNC_ACQUIRE and semaphore_call != 0:
        fn = py_func_new_bound(_py_semaphore_acquire_entry, captures, cstr("acquire"), o)
    elif op == _SYNC_ACQUIRE:
        fn = py_func_new_bound(_py_sync_acquire_entry, captures, cstr("acquire"), o)
    elif op == _SYNC_RELEASE and semaphore_call != 0:
        fn = py_func_new_bound(_py_semaphore_release_entry, captures, cstr("release"), o)
    elif op == _SYNC_RELEASE:
        fn = py_func_new_bound(_py_sync_release_entry, captures, cstr("release"), o)
    elif op == _SYNC_SET:
        fn = py_func_new_bound(_py_sync_set_entry, captures, cstr("set"), o)
    elif op == _SYNC_CLEAR:
        fn = py_func_new_bound(_py_sync_clear_entry, captures, cstr("clear"), o)
    elif op == _SYNC_IS_SET:
        fn = py_func_new_bound(_py_sync_is_set_entry, captures, cstr("is_set"), o)
    elif op == _SYNC_WAIT:
        fn = py_func_new_bound(_py_sync_wait_entry, captures, cstr("wait"), o)
    elif op == _SYNC_START:
        fn = py_func_new_bound(_py_thread_start_entry, captures, cstr("start"), o)
    elif op == _SYNC_JOIN:
        fn = py_func_new_bound(_py_thread_join_entry, captures, cstr("join"), o)
    elif op == _SYNC_IS_ALIVE:
        fn = py_func_new_bound(_py_thread_is_alive_entry, captures, cstr("is_alive"), o)
    elif op == _SYNC_NOTIFY_ALL:
        fn = py_func_new_bound(_py_sync_notify_all_entry, captures, cstr("notify_all"), o)
    elif op == _SYNC_WAIT_FOR:
        fn = py_func_new_bound(_py_sync_wait_for_entry, captures, cstr("wait_for"), o)
    elif op == _SYNC_LOCKED:
        fn = py_func_new_bound(_py_sync_locked_entry, captures, cstr("locked"), o)
    else:
        fn = py_func_new_bound(_py_sync_notify_entry, captures, cstr("notify"), o)
    py_decref(captures)
    return fn


def _py_lock_context_bound(o, want_exit: int):
    # `with lock:` on a *dynamically typed* lock.  The static lowering in
    # `native_threading` already emits acquire/release when the receiver's
    # type is known, but a lock read out of an untyped container
    # (`self._locks[shard]`) reaches the generic attribute path -- which had
    # no `__enter__`, so a self-hosted parallel link died with
    # "'object' object has no attribute '__enter__'".
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, o)
    if want_exit != 0:
        fn = py_func_new_bound(_py_lock_exit_entry, captures, cstr("__exit__"), o)
    else:
        fn = py_func_new_bound(_py_lock_enter_entry, captures, cstr("__enter__"), o)
    py_decref(captures)
    return fn


# Both stored bound-method construction and invocation own their scratch values
# through the same slot/lease contract used by ordinary call boundaries.
_BOUND_LIST_INPUT0 = 0
_BOUND_LIST_INPUT1 = 1
_BOUND_LIST_VALUE = 2
_BOUND_LIST_ITEM = 3
_BOUND_LIST_RESULT = 4
_BOUND_LIST_ERROR = 5
_BOUND_LIST_SLOT_COUNT = 6
_BOUND_LIST_INPUT_COUNT = 2

define_global_i32("pcc_bound_list_borrowed_map", -2)
define_global_i32("pcc_bound_list_owned_map", 6)


def _bound_list_adopt(slots, tokens, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = pcc_gc_foreign_lease_acquire(slot)
    store_i64(tokens, index * C_POINTER_SIZE, token)
    if token < 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(7, cstr("bound list method owner lease failed")))
        return -1
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("bound list method allocation failed")))
        return -1
    return -1 if py_err_occurred() != 0 else 0


def _bound_list_begin(borrowed, slots, tokens) -> int:
    pcc_gc_frame_enter(global_addr("pcc_bound_list_borrowed_map"), borrowed)
    memset(slots, 0, _BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    index: int = 0
    while index < _BOUND_LIST_SLOT_COUNT:
        store_i64(tokens, index * C_POINTER_SIZE, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_bound_list_owned_map"), slots)
    index = 0
    while index < _BOUND_LIST_INPUT_COUNT:
        token: int = pcc_gc_root_copy_borrowed_lease(
            ptr_add(slots, index * C_POINTER_SIZE),
            ptr_add(borrowed, index * C_POINTER_SIZE),
        )
        store_i64(tokens, index * C_POINTER_SIZE, token)
        if token < 0:
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(7, cstr("bound list method input owner failed")))
            return -1
        index = index + 1
    return 0


def _bound_list_clear(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = load_i64(tokens, index * C_POINTER_SIZE)
    if token >= 0:
        if pcc_gc_foreign_lease_release(slot, token) != 0:
            pcc_platform_abort()
            return
    store_i64(tokens, index * C_POINTER_SIZE, -1)
    pcc_gc_store_root(slot, null())


def _bound_list_finish(borrowed, slots, tokens, status: int):
    if py_err_occurred() != 0:
        status = -1
    error = ptr_add(slots, _BOUND_LIST_ERROR * C_POINTER_SIZE)
    result = ptr_add(slots, _BOUND_LIST_RESULT * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, _BOUND_LIST_INPUT_COUNT * C_POINTER_SIZE)
    _bound_list_clear(slots, tokens, _BOUND_LIST_ITEM)
    _bound_list_clear(slots, tokens, _BOUND_LIST_VALUE)
    _bound_list_clear(slots, tokens, _BOUND_LIST_INPUT1)
    _bound_list_clear(slots, tokens, _BOUND_LIST_INPUT0)
    if status != 0:
        _bound_list_clear(slots, tokens, _BOUND_LIST_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token: int = load_i64(tokens, _BOUND_LIST_RESULT * C_POINTER_SIZE)
    if token >= 0 and pcc_gc_foreign_lease_release(result, token) != 0:
        pcc_platform_abort()
        return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


@c_abi_export("pcc_list_append_bound_entry")
def _py_list_append_bound_entry(captures, args):
    borrowed = stack_alloc(_BOUND_LIST_INPUT_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, _BOUND_LIST_INPUT0 * C_POINTER_SIZE, captures)
    store_ptr(borrowed, _BOUND_LIST_INPUT1 * C_POINTER_SIZE, args)
    slots = stack_alloc(_BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    status: int = _bound_list_begin(borrowed, slots, tokens)
    if status == 0:
        nargs: int = py_tuple_len(load_ptr(slots, _BOUND_LIST_INPUT1 * C_POINTER_SIZE))
        if nargs != 1:
            message = stack_alloc(96)
            at: int = _cstr_append(message, 0, cstr("list.append() takes exactly one argument ("))
            at = _bound_method_decimal(message, at, nargs)
            store_i8(message, _cstr_append(message, at, cstr(" given)")), 0)
            py_raise_owned(py_exc_new(3, message))
            status = -1
    if status == 0:
        store_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _BOUND_LIST_INPUT0 * C_POINTER_SIZE), 0))
        status = _bound_list_adopt(slots, tokens, _BOUND_LIST_VALUE)
    if status == 0:
        store_ptr(slots, _BOUND_LIST_ITEM * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _BOUND_LIST_INPUT1 * C_POINTER_SIZE), 0))
        status = _bound_list_adopt(slots, tokens, _BOUND_LIST_ITEM)
    if status == 0:
        py_list_append(load_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE),
                       load_ptr(slots, _BOUND_LIST_ITEM * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            status = -1
        else:
            value = global_load_ptr("py_None")
            py_incref(value)
            store_ptr(slots, _BOUND_LIST_RESULT * C_POINTER_SIZE, value)
            status = _bound_list_adopt(slots, tokens, _BOUND_LIST_RESULT)
    return _bound_list_finish(borrowed, slots, tokens, status)


def _py_list_append_bound(o):
    borrowed = stack_alloc(_BOUND_LIST_INPUT_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, _BOUND_LIST_INPUT0 * C_POINTER_SIZE, o)
    store_ptr(borrowed, _BOUND_LIST_INPUT1 * C_POINTER_SIZE, null())
    slots = stack_alloc(_BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    status: int = _bound_list_begin(borrowed, slots, tokens)
    if status == 0:
        store_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE, py_tuple_new(1))
        status = _bound_list_adopt(slots, tokens, _BOUND_LIST_VALUE)
    if status == 0:
        py_tuple_set_item(load_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE), 0,
                          load_ptr(slots, _BOUND_LIST_INPUT0 * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            status = -1
    if status == 0:
        store_ptr(slots, _BOUND_LIST_RESULT * C_POINTER_SIZE, py_func_new_bound(
            _py_list_append_bound_entry,
            load_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE), cstr("append"),
            load_ptr(slots, _BOUND_LIST_INPUT0 * C_POINTER_SIZE),
        ))
        status = _bound_list_adopt(slots, tokens, _BOUND_LIST_RESULT)
    return _bound_list_finish(borrowed, slots, tokens, status)


def _py_list_pop_bound_entry(captures, args):
    lst = py_tuple_get(captures, 0)
    if ptr_is_null(lst) != 0:
        return null()
    nargs: int = 0
    if ptr_is_null(args) == 0:
        if is_tagged_int(args) == 0:
            if load_i32(args, 8) == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
                nargs = py_tuple_len(args)
    if nargs > 1:
        py_decref(lst)
        exc = py_exc_new(3, cstr("list.pop expected at most 1 argument"))
        py_raise_owned(exc)
        return null()
    idx: int = -1
    if nargs == 1:
        idx_obj = py_tuple_get(args, 0)
        if ptr_is_null(idx_obj) != 0:
            py_decref(lst)
            return null()
        idx = py_int_value_i64(idx_obj)
        py_decref(idx_obj)
        if py_err_occurred() != 0:
            py_decref(lst)
            return null()
    out = py_list_pop(lst, idx)
    py_decref(lst)
    return out


def _py_dict_pop_bound_entry(captures, args):
    d = py_tuple_get(captures, 0)
    if ptr_is_null(d) != 0:
        return null()
    nargs: int = 0
    if ptr_is_null(args) == 0:
        if is_tagged_int(args) == 0:
            if load_i32(args, 8) == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
                nargs = py_tuple_len(args)
    if nargs < 1:
        py_decref(d)
        exc = py_exc_new(3, cstr("dict.pop expected at least 1 argument"))
        py_raise_owned(exc)
        return null()
    if nargs > 2:
        py_decref(d)
        exc = py_exc_new(3, cstr("dict.pop expected at most 2 arguments"))
        py_raise_owned(exc)
        return null()
    key = py_tuple_get(args, 0)
    if ptr_is_null(key) != 0:
        py_decref(d)
        return null()
    out = py_dict_take(d, key)
    if ptr_is_null(out) != 0 and py_err_occurred() == 0:
        if nargs == 2:
            out = py_tuple_get(args, 1)
        else:
            exc = py_exc_new_with_value(4, key)  # PY_EXC_KEYERROR
            py_raise_owned(exc)
    py_decref(key)
    py_decref(d)
    return out


def _py_set_pop_bound_entry(captures, args):
    # Each NEW owner is published before retiring the previous one. In
    # particular receiver cleanup may finalize a key or trigger moving GC.
    borrowed = stack_alloc(_BOUND_LIST_INPUT_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, _BOUND_LIST_INPUT0 * C_POINTER_SIZE, captures)
    store_ptr(borrowed, _BOUND_LIST_INPUT1 * C_POINTER_SIZE, args)
    slots = stack_alloc(_BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_BOUND_LIST_SLOT_COUNT * C_POINTER_SIZE)
    status: int = _bound_list_begin(borrowed, slots, tokens)
    if status == 0:
        actual = load_ptr(slots, _BOUND_LIST_INPUT1 * C_POINTER_SIZE)
        if ptr_is_null(actual) == 0 and is_tagged_int(actual) == 0 and load_i32(actual, 8) == PY_TYPE_TUPLE:
            if py_tuple_len(actual) != 0:
                py_raise_owned(py_exc_new(3, cstr("set.pop expected no arguments")))
                status = -1
    if status == 0:
        store_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _BOUND_LIST_INPUT0 * C_POINTER_SIZE), 0))
        status = _bound_list_adopt(slots, tokens, _BOUND_LIST_VALUE)
    if status == 0:
        store_ptr(slots, _BOUND_LIST_RESULT * C_POINTER_SIZE,
                  py_set_pop(load_ptr(slots, _BOUND_LIST_VALUE * C_POINTER_SIZE)))
        status = _bound_list_adopt(slots, tokens, _BOUND_LIST_RESULT)
    return _bound_list_finish(borrowed, slots, tokens, status)


def _py_list_pop_bound(o):
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, o)
    fn = py_func_new_bound(_py_list_pop_bound_entry, captures, cstr("pop"), o)
    py_decref(captures)
    return fn


def _py_dict_pop_bound(o):
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, o)
    fn = py_func_new_bound(_py_dict_pop_bound_entry, captures, cstr("pop"), o)
    py_decref(captures)
    return fn


# Generic dict/list/set methods and exact bytes/bytearray.find bind here when the compiler could not
# type the receiver (d.get, d.items, l.extend, s.remove, getattr(d, "keys"), ...), as
# CPython's method descriptors do. A call roots its receiver and arguments
# in one frame and runs the runtime entry the typed lowering uses.
_BOUND_METHOD_INPUT0 = 0
_BOUND_METHOD_INPUT1 = 1
_BOUND_METHOD_RECEIVER = 2
_BOUND_METHOD_ARG0 = 3
_BOUND_METHOD_ARG1 = 4
_BOUND_METHOD_ARG2 = 5
_BOUND_METHOD_RESULT = 6
_BOUND_METHOD_ERROR = 7
_BOUND_METHOD_SLOT_COUNT = 8
_BOUND_METHOD_INPUT_COUNT = 2
_BOUND_METHOD_FUNCTION_GET = 39

define_global_i32("pcc_bound_method_borrowed_map", -2)
define_global_i32("pcc_bound_method_owned_map", 8)


def _bound_method_adopt(slots, tokens, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = pcc_gc_foreign_lease_acquire(slot)
    store_i64(tokens, index * C_POINTER_SIZE, token)
    if token < 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(7, cstr("bound method owner lease failed")))
        return -1
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("bound method allocation failed")))
        return -1
    return -1 if py_err_occurred() != 0 else 0


def _bound_method_begin(borrowed, slots, tokens) -> int:
    pcc_gc_frame_enter(global_addr("pcc_bound_method_borrowed_map"), borrowed)
    memset(slots, 0, _BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
    index: int = 0
    while index < _BOUND_METHOD_SLOT_COUNT:
        store_i64(tokens, index * C_POINTER_SIZE, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_bound_method_owned_map"), slots)
    index = 0
    while index < _BOUND_METHOD_INPUT_COUNT:
        token: int = pcc_gc_root_copy_borrowed_lease(
            ptr_add(slots, index * C_POINTER_SIZE),
            ptr_add(borrowed, index * C_POINTER_SIZE),
        )
        store_i64(tokens, index * C_POINTER_SIZE, token)
        if token < 0:
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(7, cstr("bound method input owner failed")))
            return -1
        index = index + 1
    return 0


def _bound_method_clear(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = load_i64(tokens, index * C_POINTER_SIZE)
    if token >= 0:
        if pcc_gc_foreign_lease_release(slot, token) != 0:
            pcc_platform_abort()
            return
    store_i64(tokens, index * C_POINTER_SIZE, -1)
    pcc_gc_store_root(slot, null())


def _bound_method_finish(borrowed, slots, tokens, status: int):
    if py_err_occurred() != 0:
        status = -1
    error = ptr_add(slots, _BOUND_METHOD_ERROR * C_POINTER_SIZE)
    result = ptr_add(slots, _BOUND_METHOD_RESULT * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, _BOUND_METHOD_INPUT_COUNT * C_POINTER_SIZE)
    _bound_method_clear(slots, tokens, _BOUND_METHOD_ARG2)
    _bound_method_clear(slots, tokens, _BOUND_METHOD_ARG1)
    _bound_method_clear(slots, tokens, _BOUND_METHOD_ARG0)
    _bound_method_clear(slots, tokens, _BOUND_METHOD_RECEIVER)
    _bound_method_clear(slots, tokens, _BOUND_METHOD_INPUT1)
    _bound_method_clear(slots, tokens, _BOUND_METHOD_INPUT0)
    if status != 0:
        _bound_method_clear(slots, tokens, _BOUND_METHOD_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token: int = load_i64(tokens, _BOUND_METHOD_RESULT * C_POINTER_SIZE)
    if token >= 0 and pcc_gc_foreign_lease_release(result, token) != 0:
        pcc_platform_abort()
        return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


# Operations: dict 1..11, list 21..28, bytes/bytearray find 31, bytearray 32 and 35..38,
# iterator 33..34, set 41..49
# and the set algebra 50..57 (50 + py_set_call_method_slots's method code).
def _bound_method_operation(tag: int, name) -> int:
    if tag == PY_TYPE_DICT:
        if strcmp(name, cstr("get")) == 0:
            return 1
        if strcmp(name, cstr("keys")) == 0:
            return 2
        if strcmp(name, cstr("values")) == 0:
            return 3
        if strcmp(name, cstr("items")) == 0:
            return 4
        if strcmp(name, cstr("setdefault")) == 0:
            return 5
        if strcmp(name, cstr("popitem")) == 0:
            return 6
        if strcmp(name, cstr("update")) == 0:
            return 7
        if strcmp(name, cstr("copy")) == 0:
            return 8
        if strcmp(name, cstr("clear")) == 0:
            return 9
        if strcmp(name, cstr("__contains__")) == 0:
            return 10
        if strcmp(name, cstr("__getitem__")) == 0:
            return 11
    elif tag == PY_TYPE_LIST:
        if strcmp(name, cstr("extend")) == 0:
            return 21
        if strcmp(name, cstr("insert")) == 0:
            return 22
        if strcmp(name, cstr("remove")) == 0:
            return 23
        if strcmp(name, cstr("index")) == 0:
            return 24
        if strcmp(name, cstr("count")) == 0:
            return 25
        if strcmp(name, cstr("reverse")) == 0:
            return 26
        if strcmp(name, cstr("copy")) == 0:
            return 27
        if strcmp(name, cstr("clear")) == 0:
            return 28
    elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        if strcmp(name, cstr("find")) == 0:
            return 31
        if tag == PY_TYPE_BYTEARRAY:
            if strcmp(name, cstr("pop")) == 0:
                return 32
            if strcmp(name, cstr("append")) == 0:
                return 35
            if strcmp(name, cstr("extend")) == 0:
                return 36
            if strcmp(name, cstr("insert")) == 0:
                return 37
            if strcmp(name, cstr("reverse")) == 0:
                return 38
    elif tag == PY_TYPE_SET:
        if strcmp(name, cstr("add")) == 0:
            return 41
        if strcmp(name, cstr("remove")) == 0:
            return 42
        if strcmp(name, cstr("discard")) == 0:
            return 43
        if strcmp(name, cstr("clear")) == 0:
            return 44
        if strcmp(name, cstr("copy")) == 0:
            return 45
        if strcmp(name, cstr("issubset")) == 0:
            return 46
        if strcmp(name, cstr("issuperset")) == 0:
            return 47
        if strcmp(name, cstr("isdisjoint")) == 0:
            return 48
        if strcmp(name, cstr("__contains__")) == 0:
            return 49
        if strcmp(name, cstr("union")) == 0:
            return 50
        if strcmp(name, cstr("intersection")) == 0:
            return 51
        if strcmp(name, cstr("difference")) == 0:
            return 52
        if strcmp(name, cstr("update")) == 0:
            return 53
        if strcmp(name, cstr("intersection_update")) == 0:
            return 54
        if strcmp(name, cstr("difference_update")) == 0:
            return 55
        if strcmp(name, cstr("symmetric_difference")) == 0:
            return 56
        if strcmp(name, cstr("symmetric_difference_update")) == 0:
            return 57
    elif tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        if strcmp(name, cstr("__next__")) == 0:
            return 33
        if strcmp(name, cstr("__iter__")) == 0:
            return 34
    return 0


def _bound_method_name(operation: int):
    if operation == _BOUND_METHOD_FUNCTION_GET:
        return cstr("__get__")
    if operation == 1:
        return cstr("get")
    if operation == 2:
        return cstr("keys")
    if operation == 3:
        return cstr("values")
    if operation == 4:
        return cstr("items")
    if operation == 5:
        return cstr("setdefault")
    if operation == 6:
        return cstr("popitem")
    if operation == 7:
        return cstr("update")
    if operation == 8 or operation == 27:
        return cstr("copy")
    if operation == 9 or operation == 28:
        return cstr("clear")
    if operation == 10:
        return cstr("__contains__")
    if operation == 11:
        return cstr("__getitem__")
    if operation == 21:
        return cstr("extend")
    if operation == 22:
        return cstr("insert")
    if operation == 23:
        return cstr("remove")
    if operation == 24:
        return cstr("index")
    if operation == 25:
        return cstr("count")
    if operation == 31:
        return cstr("find")
    if operation == 32:
        return cstr("pop")
    if operation == 33:
        return cstr("__next__")
    if operation == 34:
        return cstr("__iter__")
    if operation == 35:
        return cstr("append")
    if operation == 36:
        return cstr("extend")
    if operation == 37:
        return cstr("insert")
    if operation == 38:
        return cstr("reverse")
    if operation == 41:
        return cstr("add")
    if operation == 42:
        return cstr("remove")
    if operation == 43:
        return cstr("discard")
    if operation == 44:
        return cstr("clear")
    if operation == 45:
        return cstr("copy")
    if operation == 46:
        return cstr("issubset")
    if operation == 47:
        return cstr("issuperset")
    if operation == 48:
        return cstr("isdisjoint")
    if operation == 49:
        return cstr("__contains__")
    if operation == 50:
        return cstr("union")
    if operation == 51:
        return cstr("intersection")
    if operation == 52:
        return cstr("difference")
    if operation == 53:
        return cstr("update")
    if operation == 54:
        return cstr("intersection_update")
    if operation == 55:
        return cstr("difference_update")
    if operation == 56:
        return cstr("symmetric_difference")
    if operation == 57:
        return cstr("symmetric_difference_update")
    return cstr("reverse")


def _bound_method_arity(operation: int) -> int:
    # kind * 100 + minimum * 10 + maximum. Kinds select CPython's texts:
    # 0 "takes no arguments", 1 "takes exactly one argument",
    # 2 "expected at least/at most", 3 "expected N arguments", 4 the same
    # without the method's name, as CPython's slot wrappers say it.
    if operation == 1 or operation == 5 or operation == _BOUND_METHOD_FUNCTION_GET:
        return 212
    if operation == 7 or operation == 32:
        return 201
    if operation == 10 or operation == 11 or operation == 21 or operation == 23 or operation == 25:
        return 111
    if operation == 35 or operation == 36:
        return 111
    if operation == 22 or operation == 37:
        return 322
    if operation == 33 or operation == 34:
        return 400
    if operation == 24 or operation == 31:
        return 213
    if operation == 41 or operation == 42 or operation == 43 or (
            operation >= 46 and operation <= 49):
        return 111
    if operation >= 50:
        # The set algebra binds its own variadic arguments.
        return -1
    return 0


def _bound_method_decimal(message, at: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    while count == 0 or value > 0:
        quotient: int = unsigned_div_i64(value, 10)
        store_i8(digits, 23 - count, 48 + value - quotient * 10)
        value = quotient
        count = count + 1
    while count > 0:
        store_i8(message, at, load_i8(digits, 24 - count))
        at = at + 1
        count = count - 1
    return at


def _builtin_arity_error(owner, maximum: int, given: int):
    """The vectorcall check: "str expected at most 3 arguments, got 4"."""
    message = stack_alloc(96)
    at: int = _cstr_append(message, 0, owner)
    at = _cstr_append(message, at, cstr(" expected at most "))
    at = _bound_method_decimal(message, at, maximum)
    at = _cstr_append(message, at, cstr(" argument, got ") if maximum == 1 else cstr(" arguments, got "))
    at = _bound_method_decimal(message, at, given)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


def _bound_method_arity_error(operation: int, kind: int, minimum: int,
                              maximum: int, given: int) -> int:
    message = stack_alloc(160)
    at: int = 0
    if kind == 0 or kind == 1:
        if operation < 20:
            at = _cstr_append(message, at, cstr("dict."))
        elif operation == 35 or operation == 36 or operation == 38:
            at = _cstr_append(message, at, cstr("bytearray."))
        elif operation < 40:
            at = _cstr_append(message, at, cstr("list."))
        else:
            at = _cstr_append(message, at, cstr("set."))
        at = _cstr_append(message, at, _bound_method_name(operation))
        if kind == 0:
            at = _cstr_append(message, at, cstr("() takes no arguments ("))
        else:
            at = _cstr_append(message, at, cstr("() takes exactly one argument ("))
        at = _bound_method_decimal(message, at, given)
        at = _cstr_append(message, at, cstr(" given)"))
    else:
        if kind != 4:
            at = _cstr_append(message, at, _bound_method_name(operation))
            at = _cstr_append(message, at, cstr(" "))
        bound: int = minimum
        if kind == 3 or kind == 4:
            at = _cstr_append(message, at, cstr("expected "))
        elif given < minimum:
            at = _cstr_append(message, at, cstr("expected at least "))
        else:
            at = _cstr_append(message, at, cstr("expected at most "))
            bound = maximum
        at = _bound_method_decimal(message, at, bound)
        if bound == 1:
            at = _cstr_append(message, at, cstr(" argument, got "))
        else:
            at = _cstr_append(message, at, cstr(" arguments, got "))
        at = _bound_method_decimal(message, at, given)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))
    return -1


def _bound_method_body(slots, tokens) -> int:
    captures = load_ptr(slots, _BOUND_METHOD_INPUT0 * C_POINTER_SIZE)
    # The operation is a small int held by the rooted captures tuple.
    operation: int = py_int_value_i64(
        load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
    args = load_ptr(slots, _BOUND_METHOD_INPUT1 * C_POINTER_SIZE)
    nargs: int = 0
    if ptr_is_null(args) == 0 and is_tagged_int(args) == 0:
        if load_i32(args, 8) == PY_TYPE_TUPLE:
            nargs = py_tuple_len(args)
    arity: int = _bound_method_arity(operation)
    if arity < 0:
        return _bound_method_set_algebra(slots, tokens, captures, args, operation - 50)
    kind: int = unsigned_div_i64(arity, 100)
    minimum: int = unsigned_div_i64(arity, 10) - kind * 10
    maximum: int = arity - unsigned_div_i64(arity, 10) * 10
    if nargs < minimum or nargs > maximum:
        return _bound_method_arity_error(operation, kind, minimum, maximum, nargs)
    store_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE, py_tuple_get(captures, 0))
    if _bound_method_adopt(slots, tokens, _BOUND_METHOD_RECEIVER) != 0:
        return -1
    if nargs >= 1:
        store_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE, py_tuple_get(args, 0))
        if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG0) != 0:
            return -1
    if nargs >= 2:
        store_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE, py_tuple_get(args, 1))
        if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG1) != 0:
            return -1
    elif operation == 1 or operation == 5:
        none = global_load_ptr("py_None")
        py_incref(none)
        store_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE, none)
        if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG1) != 0:
            return -1
    if nargs >= 3:
        store_ptr(slots, _BOUND_METHOD_ARG2 * C_POINTER_SIZE, py_tuple_get(args, 2))
        if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG2) != 0:
            return -1
    receiver = load_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE)
    argument = load_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE)
    result = null()
    returns_none: int = 0
    if operation == _BOUND_METHOD_FUNCTION_GET:
        # CPython wrap_descr_get rejects two missing arguments before
        # invoking either func_descr_get or method_descr_get. A bound
        # method keeps its original receiver even when passed another.
        missing: int = ptr_eq(argument, global_load_ptr("py_None"))
        if missing != 0:
            owner = load_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE)
            if nargs == 1 or ptr_eq(owner, global_load_ptr("py_None")) != 0:
                py_raise_owned(py_exc_new(3, cstr("__get__(None, None) is invalid")))
                return -1
        if missing != 0 or py_func_kind(receiver) == 2:
            py_incref(receiver)
            result = receiver
        else:
            result = py_instance_bind_method(receiver, argument, cstr("method"))
    elif operation == 1 or operation == 5:
        status: int = 0
        if operation == 1:
            status = py_dict_get_default_slots(
                ptr_add(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE),
                ptr_add(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE),
                ptr_add(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE),
                ptr_add(slots, _BOUND_METHOD_RESULT * C_POINTER_SIZE))
        else:
            status = py_dict_setdefault_slots(
                ptr_add(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE),
                ptr_add(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE),
                ptr_add(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE),
                ptr_add(slots, _BOUND_METHOD_RESULT * C_POINTER_SIZE))
        if status != 0:
            return -1
        return _bound_method_adopt(slots, tokens, _BOUND_METHOD_RESULT)
    elif operation == 2:
        result = py_dict_view_new(receiver, 0)
    elif operation == 3:
        result = py_dict_view_new(receiver, 1)
    elif operation == 4:
        result = py_dict_view_new(receiver, 2)
    elif operation == 6:
        result = py_dict_popitem(receiver)
    elif operation == 7:
        if nargs == 1:
            if py_dict_update_slots(
                    ptr_add(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE),
                    ptr_add(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE)) != 0:
                return -1
        returns_none = 1
    elif operation == 8:
        result = py_copy_copy(receiver)
    elif operation == 9:
        py_dict_clear(receiver)
        returns_none = 1
    elif operation == 10:
        found: int = py_dict_contains(receiver, argument)
        if py_err_occurred() != 0:
            return -1
        result = py_bool_from_bit(found)
    elif operation == 11:
        result = py_dict_getitem(receiver, argument)
    elif operation == 21:
        py_list_extend(receiver, argument)
        returns_none = 1
    elif operation == 22:
        position: int = py_obj_index_i64(argument)
        if py_err_occurred() != 0:
            return -1
        py_list_insert(load_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE), position,
                       load_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE))
        returns_none = 1
    elif operation == 23:
        py_list_remove(receiver, argument)
        returns_none = 1
    elif operation == 24:
        # __index__ may run user code; the bounds stay in their rooted slots.
        start: int = 0
        stop: int = 9223372036854775807
        if nargs >= 2:
            start = py_search_bound_i64(load_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE))
            if py_err_occurred() != 0:
                return -1
        if nargs >= 3:
            stop = py_search_bound_i64(load_ptr(slots, _BOUND_METHOD_ARG2 * C_POINTER_SIZE))
            if py_err_occurred() != 0:
                return -1
        found_at: int = py_list_index_range(
            load_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE),
            load_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE), start, stop)
        if py_err_occurred() != 0:
            return -1
        result = py_int_from_i64(found_at)
    elif operation == 25:
        counted: int = py_list_count(receiver, argument)
        if py_err_occurred() != 0:
            return -1
        result = py_int_from_i64(counted)
    elif operation == 26:
        py_list_reverse(receiver)
        returns_none = 1
    elif operation == 27:
        result = py_list_copy(receiver)
    elif operation == 28:
        py_list_clear(receiver)
        returns_none = 1
    elif operation == 33:
        result = py_obj_next(receiver)
    elif operation == 34:
        result = py_obj_iter(receiver)
    elif operation == 35:
        result = py_bytearray_append(receiver, argument)
    elif operation == 36:
        result = py_bytearray_extend(receiver, argument)
    elif operation == 37:
        result = py_bytearray_insert(receiver, argument,
                                     load_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE))
    elif operation == 38:
        py_bytearray_reverse(receiver)
        returns_none = 1
    elif operation == 32:
        # Only omission means "last". An explicit argument must implement
        # __index__ and fit Py_ssize_t before the existing shrink kernel runs.
        if nargs != 0:
            normalized = ptr_add(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE)
            if py_obj_index_slots(ptr_add(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE),
                                  normalized) != 0:
                return -1
            if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG1) != 0:
                return -1
            overflow = stack_alloc(4)
            py_int_to_i64(load_ptr(normalized, 0), overflow)
            if load_i32(overflow, 0) != 0:
                py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C ssize_t")))
                return -1
        result = py_bytearray_pop(load_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE),
                                  load_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE))
    elif operation == 41:
        py_set_add(receiver, argument)
        returns_none = 1
    elif operation == 42 or operation == 43:
        removed: int = py_set_remove(receiver, argument)
        if py_err_occurred() != 0:
            return -1
        if removed < 0 and operation == 42:
            # KeyError carries the missing key, as CPython's set_remove.
            py_raise_owned(py_exc_new_with_value(
                4, load_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE)))
            return -1
        returns_none = 1
    elif operation == 44:
        py_set_clear(receiver)
        if py_err_occurred() != 0:
            return -1
        returns_none = 1
    elif operation == 45:
        if py_set_is_frozen(receiver) != 0:
            # frozenset.copy() is the frozenset itself.
            py_incref(receiver)
            result = receiver
        else:
            result = py_set_from_iterable(receiver)
    elif operation == 46 or operation == 47 or operation == 48:
        contained: int = 0
        if operation == 46:
            contained = py_set_issubset(receiver, argument)
        elif operation == 47:
            contained = py_set_issuperset(receiver, argument)
        else:
            contained = py_set_isdisjoint(receiver, argument)
        if py_err_occurred() != 0:
            return -1
        result = py_bool_from_bit(1 if contained != 0 else 0)
    elif operation == 49:
        member: int = py_set_contains(receiver, argument)
        if py_err_occurred() != 0:
            return -1
        result = py_bool_from_bit(1 if member != 0 else 0)
    elif operation == 31:
        # Binary find binds both slice bounds before validating its needle.
        # Each conversion can call user code; reload only from leased roots.
        start: int = 0
        stop: int = 9223372036854775807
        if nargs >= 2:
            start = py_method_bound_i64(load_ptr(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE), 0)
            if py_err_occurred() != 0:
                return -1
        if nargs >= 3:
            stop = py_method_bound_i64(load_ptr(slots, _BOUND_METHOD_ARG2 * C_POINTER_SIZE), stop)
            if py_err_occurred() != 0:
                return -1
        indexed: int = py_obj_has_index(load_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        needle_index: int = _BOUND_METHOD_ARG0
        if indexed != 0:
            # Both scalar bounds are now final. Reuse the start owner slot for
            # the exact arbitrary-precision index, keeping the original needle
            # and args alive. The kernel rejects every out-of-byte-range int
            # with ValueError, including values larger than a machine integer.
            _bound_method_clear(slots, tokens, _BOUND_METHOD_ARG1)
            if py_obj_index_slots(
                    ptr_add(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE),
                    ptr_add(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE)) != 0:
                return -1
            if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG1) != 0:
                return -1
            needle_index = _BOUND_METHOD_ARG1
        found_at: int = py_bytes_find_range(
            load_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE),
            load_ptr(slots, needle_index * C_POINTER_SIZE), start, stop)
        if py_err_occurred() != 0:
            return -1
        result = py_int_from_i64(found_at)
    if py_err_occurred() != 0:
        return -1
    if returns_none != 0:
        result = global_load_ptr("py_None")
        py_incref(result)
    store_ptr(slots, _BOUND_METHOD_RESULT * C_POINTER_SIZE, result)
    return _bound_method_adopt(slots, tokens, _BOUND_METHOD_RESULT)


def _bound_method_set_algebra(slots, tokens, captures, args, method: int) -> int:
    """union/intersection/difference/update families from a bound method.

    py_set_call_method_slots binds the variadic positional iterables exactly
    as the typed lowering does, from rooted slots; this frame owns them.
    """
    store_ptr(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE, py_tuple_get(captures, 0))
    if _bound_method_adopt(slots, tokens, _BOUND_METHOD_RECEIVER) != 0:
        return -1
    args_index: int = _BOUND_METHOD_INPUT1
    if ptr_is_null(args) != 0 or is_tagged_int(args) != 0 or load_i32(args, 8) != PY_TYPE_TUPLE:
        store_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE, py_tuple_new(0))
        if _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG0) != 0:
            return -1
        args_index = _BOUND_METHOD_ARG0
    # ARG1 stays empty: a bound method call carries no keyword arguments.
    if py_set_call_method_slots(
            ptr_add(slots, _BOUND_METHOD_RECEIVER * C_POINTER_SIZE), method,
            ptr_add(slots, args_index * C_POINTER_SIZE),
            ptr_add(slots, _BOUND_METHOD_ARG1 * C_POINTER_SIZE),
            ptr_add(slots, _BOUND_METHOD_RESULT * C_POINTER_SIZE)) != 0:
        return -1
    return _bound_method_adopt(slots, tokens, _BOUND_METHOD_RESULT)


@c_abi_export("pcc_container_bound_method_entry")
def _py_bound_method_entry(captures, args):
    borrowed = stack_alloc(_BOUND_METHOD_INPUT_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, _BOUND_METHOD_INPUT0 * C_POINTER_SIZE, captures)
    store_ptr(borrowed, _BOUND_METHOD_INPUT1 * C_POINTER_SIZE, args)
    slots = stack_alloc(_BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
    status: int = _bound_method_begin(borrowed, slots, tokens)
    if status == 0:
        status = _bound_method_body(slots, tokens)
    return _bound_method_finish(borrowed, slots, tokens, status)


@c_abi_export("pcc_container_method_call_roots")
def pcc_container_method_call_roots(method, sources, count: i64, result_slot) -> i64:
    """Call a bound method of a list, dict or set that a loop keeps in a name,
    as ``append(x)``, with the roots of its arguments.

    0 with the NEW result in the empty root ``result_slot``, or -1 with an
    exception. 1 for any other callable, method or number of arguments, which
    takes the entry above with a tuple of its arguments. The caller's roots
    hold ``method``, and with it the container, and the arguments.
    """
    if ptr_is_null(method) != 0 or is_tagged_int(method) != 0 or count < 1:
        return 1
    if load_i32(method, 8) != PY_TYPE_FUNC:
        return 1
    entry = load_ptr(method, 56)
    receiver = ptr_add(load_ptr(method, 64), PYTUPLEOBJECT_ITEMS_OFFSET)
    if ptr_eq(entry, function_addr("pcc_list_append_bound_entry")) != 0:
        if count != 1:
            return 1
        py_list_append(load_ptr(receiver, 0), load_ptr(load_ptr(sources, 0), 0))
    elif ptr_eq(entry, function_addr("pcc_container_bound_method_entry")) == 0:
        return 1
    else:
        # The operations of _bound_method_body.
        operation: int = py_int_value_i64(load_ptr(receiver, C_POINTER_SIZE))
        if operation == 41:
            if count != 1:
                return 1
            py_set_add(load_ptr(receiver, 0), load_ptr(load_ptr(sources, 0), 0))
        elif (operation == 1 or operation == 5) and count <= 2:
            if count == 1:
                absent = global_addr("py_None")
            else:
                absent = load_ptr(sources, C_POINTER_SIZE)
            status: int = 0
            if operation == 1:
                status = py_dict_get_default_slots(receiver, load_ptr(sources, 0), absent, result_slot)
            else:
                status = py_dict_setdefault_slots(receiver, load_ptr(sources, 0), absent, result_slot)
            if status != 0:
                return -1
            return i64(pcc_gc_publish_owned_root(result_slot))
        else:
            return 1
    if py_err_occurred() != 0:
        return -1
    value = global_load_ptr("py_None")
    py_incref(value)
    store_ptr(result_slot, 0, value)
    return i64(pcc_gc_publish_owned_root(result_slot))


@c_abi_export("py_bound_dict_update_keywords")
def py_bound_dict_update_keywords(fn, args, kwargs):
    """`d.update(other, **kwargs)` through a bound `dict.update`, the one
    container method a bound wrapper serves that takes keyword arguments.

    The positional argument is applied first, then the keywords, as
    dict.update does (Library Reference, Mapping Types). Returns a new
    reference to None, or NULL with an exception; NULL without an exception
    when `fn` is not a bound `dict.update`, whose caller rejects keywords.
    The caller keeps `fn`, which holds the captures, and `kwargs` rooted.
    """
    if ptr_eq(load_ptr(fn, 56), function_addr("pcc_container_bound_method_entry")) == 0:
        return null()
    captures = load_ptr(fn, 64)
    if ptr_is_null(captures) != 0:
        return null()
    # The operation is a small int held by the captures tuple (see
    # _bound_method_body); 7 is dict.update.
    operation: int = py_int_value_i64(
        load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
    if operation != 7:
        return null()
    result = _py_bound_method_entry(captures, args)
    if ptr_is_null(result) != 0:
        return null()
    receiver = py_tuple_get(captures, 0)
    py_dict_update(receiver, kwargs)
    py_decref(receiver)
    if py_err_occurred() != 0:
        py_decref(result)
        return null()
    return result


def _py_bound_method(o, operation: int):
    borrowed = stack_alloc(_BOUND_METHOD_INPUT_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, _BOUND_METHOD_INPUT0 * C_POINTER_SIZE, o)
    store_ptr(borrowed, _BOUND_METHOD_INPUT1 * C_POINTER_SIZE, null())
    slots = stack_alloc(_BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
    status: int = _bound_method_begin(borrowed, slots, tokens)
    if status == 0:
        store_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE, py_tuple_new(2))
        status = _bound_method_adopt(slots, tokens, _BOUND_METHOD_ARG0)
    if status == 0:
        captures = load_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE)
        py_tuple_set_item(captures, 0, load_ptr(slots, _BOUND_METHOD_INPUT0 * C_POINTER_SIZE))
        py_tuple_set_item(captures, 1, py_int_from_i64(operation))
        if py_err_occurred() != 0:
            status = -1
    if status == 0:
        store_ptr(slots, _BOUND_METHOD_RESULT * C_POINTER_SIZE, py_func_new_bound(
            _py_bound_method_entry,
            load_ptr(slots, _BOUND_METHOD_ARG0 * C_POINTER_SIZE), _bound_method_name(operation),
            load_ptr(slots, _BOUND_METHOD_INPUT0 * C_POINTER_SIZE),
        ))
        status = _bound_method_adopt(slots, tokens, _BOUND_METHOD_RESULT)
    return _bound_method_finish(borrowed, slots, tokens, status)


def _unbound_type_name(tag: int):
    if tag == PY_TYPE_LIST:
        return cstr("list")
    if tag == PY_TYPE_SET:
        return cstr("set")
    if tag == -6:
        return cstr("frozenset")
    if tag == PY_TYPE_BYTEARRAY:
        return cstr("bytearray")
    if tag == PY_TYPE_FUNC:
        return cstr("function")
    if tag == -5:
        return cstr("method")
    if tag == -7:
        return cstr("wrapper_descriptor")
    if tag == -9:
        return cstr("method_descriptor")
    return cstr("bytes")


def _raise_unbound_method_error(tag: int, operation: int, receiver) -> None:
    """CPython's method-descriptor TypeErrors: no receiver, or a receiver of
    another type ("descriptor 'intersection' for 'set' objects doesn't apply
    to a 'list' object"). ``__get__`` is a slot wrapper, whose texts
    differ."""
    type_name = _unbound_type_name(tag)
    method_name = _bound_method_name(operation)
    slot: int = 1 if operation == _BOUND_METHOD_FUNCTION_GET else 0
    other = cstr("")
    if ptr_is_null(receiver) == 0:
        other = _obj_type_name_cstr(receiver)
    buf = malloc(strlen(type_name) + strlen(method_name) + strlen(other) + 80)
    if ptr_is_null(buf) != 0:
        py_raise_owned(py_exc_new(3, cstr("unbound method called with a wrong receiver")))
        return
    pos: int = 0
    if slot != 0:
        pos = _cstr_append(buf, pos, cstr("descriptor '"))
        pos = _cstr_append(buf, pos, method_name)
        pos = _cstr_append(buf, pos, cstr("' of '") if ptr_is_null(receiver) != 0 else cstr("' requires a '"))
        pos = _cstr_append(buf, pos, type_name)
        if ptr_is_null(receiver) != 0:
            pos = _cstr_append(buf, pos, cstr("' object needs an argument"))
        else:
            pos = _cstr_append(buf, pos, cstr("' object but received a '"))
            pos = _cstr_append(buf, pos, other)
            pos = _cstr_append(buf, pos, cstr("'"))
    elif ptr_is_null(receiver) != 0:
        pos = _cstr_append(buf, pos, cstr("unbound method "))
        pos = _cstr_append(buf, pos, type_name)
        pos = _cstr_append(buf, pos, cstr("."))
        pos = _cstr_append(buf, pos, method_name)
        pos = _cstr_append(buf, pos, cstr("() needs an argument"))
    else:
        pos = _cstr_append(buf, pos, cstr("descriptor '"))
        pos = _cstr_append(buf, pos, method_name)
        pos = _cstr_append(buf, pos, cstr("' for '"))
        pos = _cstr_append(buf, pos, type_name)
        pos = _cstr_append(buf, pos, cstr("' objects doesn't apply to a '"))
        pos = _cstr_append(buf, pos, other)
        pos = _cstr_append(buf, pos, cstr("' object"))
    store_i8(buf, pos, 0)
    py_raise_owned(py_exc_new(3, buf))
    free(buf)


@c_abi_export("pcc_unbound_method_entry")
def _py_unbound_method_entry(captures, args):
    # ``set.intersection(a, *rest)``: the builtin type's method descriptor.
    # The first argument must be an instance of that builtin type; its bound
    # method is then called with the remaining arguments.
    tag: int = py_int_value_i64(py_tuple_get(captures, 0))
    operation: int = py_int_value_i64(py_tuple_get(captures, 1))
    count: int = py_tuple_len(args)
    if count <= 0:
        _raise_unbound_method_error(tag, operation, null())
        return null()
    receiver = py_tuple_get(args, 0)
    if ptr_is_null(receiver) != 0:
        return null()
    receiver_tag: int = -1
    if is_tagged_int(receiver) == 0:
        receiver_tag = load_i32(receiver, 8)  # the header type tag
        if receiver_tag == PY_TYPE_SET and py_set_is_frozen(receiver) != 0:
            receiver_tag = -6  # frozenset's descriptors take only frozensets
        elif receiver_tag == PY_TYPE_FUNC:
            receiver_tag = _func_type_tag(receiver)
    if receiver_tag != tag and (tag == PY_TYPE_LIST or tag == PY_TYPE_SET or tag == -6):
        # A subclass instance: act on the container it holds, past an override.
        held = py_container_subclass_storage(receiver, tag)
        if ptr_is_null(held) == 0:
            py_incref(held)
            py_decref(receiver)
            receiver = held
            receiver_tag = tag
    if receiver_tag != tag:
        _raise_unbound_method_error(tag, operation, receiver)
        py_decref(receiver)
        return null()
    if operation == _BOUND_METHOD_FUNCTION_GET:
        bound = py_obj_getattr(receiver, _bound_method_name(operation))
    else:
        bound = _py_bound_method(receiver, operation)
    py_decref(receiver)
    if ptr_is_null(bound) != 0:
        return null()
    rest = py_tuple_new(count - 1)
    if ptr_is_null(rest) != 0:
        py_decref(bound)
        return null()
    index: int = 1
    while index < count:
        item = py_tuple_get(args, index)
        py_tuple_set_item(rest, index - 1, item)
        py_decref(item)
        index = index + 1
    result = py_obj_call(bound, rest, null())
    py_decref(rest)
    py_decref(bound)
    return result


def _builtin_type_unbound_method(cls, name):
    """A builtin container type's method is its unbound descriptor
    (``set.intersection``), for the methods its instances bind; NULL
    without an error otherwise."""
    # dict and the descriptor types serve their methods from their own native
    # namespaces (py_class_getattr).
    builtin_tag: int = py_builtin_type_class_tag(cls)
    descriptor_tag: int = builtin_tag
    if builtin_tag == -6:
        # frozenset's methods are set's read-only ones; the descriptor keeps
        # -6, so it takes only frozenset receivers.
        if _set_mutator_name(name) != 0:
            return null()
        builtin_tag = PY_TYPE_SET
    operation: int = 0
    if ((builtin_tag == PY_TYPE_FUNC or builtin_tag == -4 or builtin_tag == -5
            or builtin_tag == -7 or builtin_tag == -8 or builtin_tag == -9)
            and strcmp(name, cstr("__call__")) == 0):
        return py_function_call_member()
    if builtin_tag == PY_TYPE_FUNC or builtin_tag == -5 or builtin_tag == -7 or builtin_tag == -9:
        if strcmp(name, cstr("__get__")) == 0:
            operation = _BOUND_METHOD_FUNCTION_GET
    elif builtin_tag == PY_TYPE_LIST or builtin_tag == PY_TYPE_SET:
        # bytes and bytearray, too, keep every method in their namespaces.
        operation = _bound_method_operation(builtin_tag, name)
    if operation == 0:
        return null()
    return _py_unbound_method(descriptor_tag, operation)


def _py_unbound_method(tag: int, operation: int):
    captures = py_tuple_new(2)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, py_int_from_i64(tag))
    py_tuple_set_item(captures, 1, py_int_from_i64(operation))
    result = py_func_new_bound(
        _py_unbound_method_entry, captures, _bound_method_name(operation), null(),
    )
    py_decref(captures)
    return result


def _py_set_pop_bound(o):
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, o)
    fn = py_func_new_bound(_py_set_pop_bound_entry, captures, cstr("pop"), o)
    py_decref(captures)
    return fn


def _shifted_int(value: int, shift: int):
    """The int VALUE << SHIFT as a new arbitrary-precision int object."""
    base = py_int_from_i64(value)
    if ptr_is_null(base) != 0 or shift == 0:
        return base
    count = py_int_from_i64(shift)
    if ptr_is_null(count) != 0:
        py_decref(base)
        return null()
    result = py_obj_lshift(base, count)
    py_decref(count)
    py_decref(base)
    return result


def _float_bits_integer_ratio(bits: int):
    """float.as_integer_ratio() of the IEEE-754 binary64 BITS.

    The exact value m * 2**e as (numerator, denominator) in lowest terms with
    a positive denominator: the significand's trailing zero bits cancel a
    negative exponent's powers of two. Infinity raises OverflowError and NaN
    ValueError, as CPython does; both zeros give (0, 1).
    """
    exponent_bits: int = (bits >> 52) & 0x7ff
    significand: int = bits & 0xfffffffffffff
    if exponent_bits == 0x7ff:
        if significand != 0:
            py_raise_owned(py_exc_new(2, cstr("cannot convert NaN to integer ratio")))
        else:
            py_raise_owned(py_exc_new(15, cstr("cannot convert Infinity to integer ratio")))
        return null()
    exponent: int = -1074
    if exponent_bits != 0:
        significand = significand | 0x10000000000000
        exponent = exponent_bits - 1075
    if significand == 0:
        exponent = 0
    while exponent < 0 and (significand & 1) == 0:
        significand = significand >> 1
        exponent = exponent + 1
    if bits < 0:
        significand = 0 - significand
    numerator_shift: int = 0
    denominator_shift: int = 0
    if exponent > 0:
        numerator_shift = exponent
    else:
        denominator_shift = 0 - exponent
    numerator = _shifted_int(significand, numerator_shift)
    if ptr_is_null(numerator) != 0:
        return null()
    denominator = _shifted_int(1, denominator_shift)
    if ptr_is_null(denominator) != 0:
        py_decref(numerator)
        return null()
    result = py_tuple_new(2)
    if ptr_is_null(result) == 0:
        py_tuple_set_item(result, 0, numerator)
        py_tuple_set_item(result, 1, denominator)
    py_decref(denominator)
    py_decref(numerator)
    return result


@c_abi_export("py_float_as_integer_ratio")
def py_float_as_integer_ratio(value):
    """float.as_integer_ratio() of the exact float ``value``, NEW (the float
    type's member, py_number_members, calls it)."""
    return _float_bits_integer_ratio(load_i64(value, PYFLOATOBJECT_VALUE_OFFSET))


_PROPERTY_ACCESSOR_OWNER = 0
_PROPERTY_ACCESSOR_RESULT = 1
_PROPERTY_ACCESSOR_ERROR = 2
_PROPERTY_ACCESSOR_SLOT_COUNT = 3

define_global_i32("pcc_property_accessor_borrowed_map", -1)
define_global_i32("pcc_property_accessor_owned_map", 3)


def _property_accessor_clear(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = load_i64(tokens, index * C_POINTER_SIZE)
    if token >= 0:
        if pcc_gc_foreign_lease_release(slot, token) != 0:
            pcc_platform_abort()
            return
    store_i64(tokens, index * C_POINTER_SIZE, -1)
    pcc_gc_store_root(slot, null())


def _property_accessor_get(descriptor, field_offset: int):
    # Retain from the actual traced field while its container is leased.
    # No borrowed raw child survives a lock wait or deferred retain logging.
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, descriptor)
    pcc_gc_frame_enter(global_addr("pcc_property_accessor_borrowed_map"), borrowed)
    slots = stack_alloc(_PROPERTY_ACCESSOR_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_PROPERTY_ACCESSOR_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PROPERTY_ACCESSOR_SLOT_COUNT * C_POINTER_SIZE)
    index: int = 0
    while index < _PROPERTY_ACCESSOR_SLOT_COUNT:
        store_i64(tokens, index * C_POINTER_SIZE, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_property_accessor_owned_map"), slots)
    owner = ptr_add(slots, _PROPERTY_ACCESSOR_OWNER * C_POINTER_SIZE)
    result = ptr_add(slots, _PROPERTY_ACCESSOR_RESULT * C_POINTER_SIZE)
    error = ptr_add(slots, _PROPERTY_ACCESSOR_ERROR * C_POINTER_SIZE)
    token: int = pcc_gc_root_copy_borrowed_lease(owner, borrowed)
    store_i64(tokens, _PROPERTY_ACCESSOR_OWNER * C_POINTER_SIZE, token)
    if token >= 0:
        source = ptr_add(load_ptr(owner, 0), field_offset)
        if ptr_is_null(load_ptr(source, 0)) != 0:
            source = global_addr("py_None")
        token = pcc_gc_root_copy_lease(result, source)
        store_i64(tokens, _PROPERTY_ACCESSOR_RESULT * C_POINTER_SIZE, token)
    status: int = 0
    if token < 0:
        status = -1
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(7, cstr("property accessor owner lease failed")))
    if py_err_occurred() != 0:
        status = -1
    py_tls_exc_swap_slot(error)
    store_ptr(borrowed, 0, null())
    _property_accessor_clear(slots, tokens, _PROPERTY_ACCESSOR_OWNER)
    if status != 0:
        _property_accessor_clear(slots, tokens, _PROPERTY_ACCESSOR_RESULT)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token = load_i64(tokens, _PROPERTY_ACCESSOR_RESULT * C_POINTER_SIZE)
    if token >= 0 and pcc_gc_foreign_lease_release(result, token) != 0:
        pcc_platform_abort()
        return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


@c_abi_export("py_obj_getattr_for_call")
def py_obj_getattr_for_call(o, name, out_self):
    # Preserve the ordinary dispatch for special and extension objects.
    # Native instances and exact str, bytes, bytearray, int, bool and float
    # receivers use the shared unbound resolution, and a class its classmethods.
    if ptr_is_null(o) != 0 or ptr_is_null(name) != 0:
        return py_obj_getattr(o, name)
    if is_tagged_int(o) != 0:
        return _builtin_getattr_for_call(o, name, out_self)
    if _cstr_is_dunder_class(name) != 0:
        return py_obj_getattr(o, name)
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        if atomic_load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0, "relaxed") != 0:
            pcc_diagnostics_runtime_log_event_code(7, 5, tag, 0, o)
        result = py_instance_getattr_for_call(o, name, out_self)
        if ptr_is_null(result) == 0:
            return result
        if py_err_occurred() != 0:
            _attribute_error_context(o, name)
            return null()
        return _raise_attribute_error(o, name)
    if (tag == PY_TYPE_STR or tag == PY_TYPE_INT or tag == PY_TYPE_BOOL or tag == PY_TYPE_FLOAT
            or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW):
        return _builtin_getattr_for_call(o, name, out_self)
    if tag == PY_TYPE_CLASS:
        method = py_class_method_for_call(o, name, out_self)
        if ptr_is_null(method) == 0 or py_err_occurred() != 0:
            return method
    return py_obj_getattr(o, name)


def _builtin_getattr_for_call(o, name, out_self):
    """A builtin receiver's method for an immediate call: its type's
    unbound native method with ``o`` stored as self, as LOAD_METHOD loads a
    method descriptor; any other attribute is loaded as before."""
    method = py_builtin_method_for_call(o, name)
    if ptr_is_null(method) == 0:
        store_ptr(out_self, 0, o)
        return method
    if py_err_occurred() != 0:
        return null()
    return py_obj_getattr(o, name)


pcc_capi_cext_object_attribute = extern("pcc_capi_cext_object_attribute", (c_ptr, c_ptr), c_ptr)
pcc_class_attr_load_alone = extern("pcc_class_attr_load_alone", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_class_attr_res_note_class_read = extern("pcc_class_attr_res_note_class_read", (c_ptr, c_ptr), c_void)
pcc_class_attr_res_note_missing = extern("pcc_class_attr_res_note_missing", (c_ptr, c_ptr), c_void)
pcc_class_attr_load_at = extern("pcc_class_attr_load_at", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_class_attr_store_alone = extern("pcc_class_attr_store_alone", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_class_attr_res_note_store = extern("pcc_class_attr_res_note_store", (c_ptr, c_ptr), c_void)


def _object_member_names():
    """What an object of any type has from object, for _names_contain."""
    return cstr(" __delattr__ __dir__ __eq__ __format__ __ge__ __getattribute__ __getstate__ __gt__ __hash__ __init__ __init_subclass__ __le__ __lt__ __ne__ __reduce__ __reduce_ex__ __repr__ __setattr__ __sizeof__ __str__ __subclasshook__ ")


def _type_special_kind(name) -> int:
    """How an object answers a special method its type defines: 1 bound to the
    object, 2 as the type has it, 0 for any other name."""
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:  # "__"
        return 0
    # No other special method can match the initial after "__".
    first: int = load_i8(name, 2)
    if first == 97:  # 'a'
        return _names_contain(cstr(" __add__ __and__ "), name)
    if first == 98:  # 'b'
        return 1 if strcmp(name, cstr("__bool__")) == 0 else 0
    if first == 99:  # 'c'
        if strcmp(name, cstr("__class_getitem__")) == 0:
            return 2
        return _names_contain(cstr(" __call__ __contains__ "), name)
    if first == 100:  # 'd'
        if strcmp(name, cstr("__doc__")) == 0:
            return 2
        return _names_contain(cstr(" __delattr__ __delitem__ __dir__ "), name)
    if first == 101:  # 'e'
        return 1 if strcmp(name, cstr("__eq__")) == 0 else 0
    if first == 102:  # 'f'
        return 1 if strcmp(name, cstr("__format__")) == 0 else 0
    if first == 103:  # 'g'
        return _names_contain(cstr(" __ge__ __getattribute__ __getitem__ __getnewargs__ __getstate__ __gt__ "), name)
    if first == 104:  # 'h'
        return 1 if strcmp(name, cstr("__hash__")) == 0 else 0
    if first == 105:  # 'i'
        if strcmp(name, cstr("__init_subclass__")) == 0:
            return 2
        return _names_contain(cstr(" __iadd__ __iand__ __imul__ __init__ __ior__ __isub__ __iter__ __ixor__ "), name)
    if first == 108:  # 'l'
        return _names_contain(cstr(" __le__ __len__ __lt__ "), name)
    if first == 109:  # 'm'
        return _names_contain(cstr(" __mod__ __mul__ "), name)
    if first == 110:  # 'n'
        return _names_contain(cstr(" __ne__ __next__ "), name)
    if first == 111:  # 'o'
        return 1 if strcmp(name, cstr("__or__")) == 0 else 0
    if first == 114:  # 'r'
        return _names_contain(cstr(" __rand__ __reduce__ __reduce_ex__ __repr__ __reversed__ __rmod__ __rmul__ __ror__ __rsub__ __rxor__ "), name)
    if first == 115:  # 's'
        if strcmp(name, cstr("__subclasshook__")) == 0:
            return 2
        return _names_contain(cstr(" __setattr__ __setitem__ __sizeof__ __str__ __sub__ "), name)
    if first == 120:  # 'x'
        return 1 if strcmp(name, cstr("__xor__")) == 0 else 0
    return 0


def _names_contain(table, name) -> int:
    """Whether the space-delimited ``table`` lists ``name``."""
    at: int = 0
    while load_i8(table, at) != 0:
        index: int = 0
        while load_i8(name, index) != 0 and load_i8(table, at + 1 + index) == load_i8(name, index):
            if load_i8(name, index) == 32:
                # A name cannot continue through the separator into a
                # second method when a group has several entries.
                return 0
            index = index + 1
        if load_i8(name, index) == 0 and load_i8(table, at + 1 + index) == 32:
            return 1
        at = at + 1
        while load_i8(table, at) != 32 and load_i8(table, at) != 0:
            at = at + 1
    return 0


def _builtin_type_special(o, name):
    """NEW special method a builtin object has from its type, or NULL without
    an exception. The tables of methods by name leave these to the type."""
    if ptr_is_null(o) != 0:
        return null()
    tag: int = PY_TYPE_INT if is_tagged_int(o) != 0 else load_i32(o, 8)
    if _cstr_is_dunder_doc(name) != 0:
        return _type_doc(o)
    if tag == PY_TYPE_CLASS or _is_instance_tag(tag) != 0:
        return null()
    kind: int = _type_special_kind(name)
    if kind == 0:
        return null()
    if tag != PY_TYPE_FUNC and tag != PY_TYPE_WEAKREF and strcmp(name, cstr("__call__")) == 0:
        # Every class has a __call__, bound to itself, from type.
        return null()
    if (tag != PY_TYPE_LIST and tag != PY_TYPE_TUPLE and tag != PY_TYPE_DICT and tag != PY_TYPE_SET
            and tag != PY_TYPE_STR and tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY
            and tag != PY_TYPE_INT and tag != PY_TYPE_BOOL and tag != PY_TYPE_FLOAT
            and tag != PY_TYPE_COMPLEX and tag != PY_TYPE_NONE and tag != PY_TYPE_FUNC
            and tag != PY_TYPE_WEAKREF and _names_contain(_object_member_names(), name) == 0):
        # The class would answer with a member of its metaclass.
        return null()
    cls = py_type_builtin(o)
    if ptr_is_null(cls) != 0:
        return null()
    found = py_obj_getattr_maybe(cls, name)
    py_decref(cls)
    if (
        ptr_is_null(found) != 0
        or kind == 2
        or is_tagged_int(found) != 0
        or load_i32(found, 8) != PY_TYPE_FUNC
    ):
        return found
    bound = py_instance_bind_method(found, o, null())
    py_decref(found)
    return bound


def _type_doc(o):
    """NEW docstring that ``o`` has from its type, or NULL."""
    cls = py_type_builtin(o)
    if ptr_is_null(cls) != 0:
        return null()
    found = py_obj_getattr_maybe(cls, cstr("__doc__"))
    py_decref(cls)
    return found


@c_abi_export("py_member_owner")
def _member_owner(function):
    """BORROWED class that an unbound method of a builtin type belongs to,
    CPython's ``__objclass__``; NULL when pcc does not record it."""
    entry = load_ptr(function, 56)
    if ptr_eq(entry, function_addr("pcc_unbound_method_entry")) != 0:
        captures = pcc_gc_load_ptr(function, ptr_add(function, 64))
        return _builtin_type_class_for_tag(py_int_to_i64(py_tuple_get(captures, 0), null()))
    if ptr_eq(entry, global_addr("pcc_str_method_entry")) != 0:
        return _builtin_type_class_for_tag(PY_TYPE_STR)
    owner = py_native_member_owner(function)
    if ptr_is_null(owner) != 0:
        cls = py_member_owner_class(function)
        if ptr_is_null(cls) == 0:
            return cls
        cls = global_load_ptr("pcc_type_cls_tuple")
        if pcc_class_owns_function(cls, function) == 0:
            cls = py_iter_adapter_type(8)  # range
            py_decref(cls)
            if pcc_class_owns_function(cls, function) == 0:
                cls = pcc_gc_load_ptr(null(), global_addr("py_frame_class_cache"))
                if ptr_is_null(cls) != 0 or pcc_class_owns_function(cls, function) == 0:
                    return null()
        return cls
    if strcmp(owner, cstr("str")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_STR)
    if strcmp(owner, cstr("bytes")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_BYTES)
    if strcmp(owner, cstr("bytearray")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_BYTEARRAY)
    if strcmp(owner, cstr("memoryview")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_MEMORYVIEW)
    if strcmp(owner, cstr("int")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_INT)
    if strcmp(owner, cstr("float")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_FLOAT)
    if strcmp(owner, cstr("complex")) == 0:
        return _builtin_type_class_for_tag(PY_TYPE_COMPLEX)
    return null()


def _native_function_lacks(tag: int, name) -> int:
    """Whether a function type of ``tag``, neither function nor method, is
    without the member ``name`` that pcc's one function layout could answer."""
    if _names_contain(cstr(" __code__ __defaults__ __kwdefaults__ __annotations__ __annotate__ __type_params__ __globals__ __closure__ __builtins__ __dict__ __func__ "), name) != 0:
        return 1
    if tag == -4:
        return 1 if strcmp(name, cstr("__objclass__")) == 0 else 0
    return 1 if strcmp(name, cstr("__module__")) == 0 else 0


def _builtin_text(owner, name, part: int):
    """NEW signature (``part`` 1) or docstring (2) of a builtin member, None when CPython has none."""
    text = pcc_builtin_doc(owner, name, part)
    if ptr_is_null(text) != 0 and py_err_occurred() == 0:
        text = global_load_ptr("py_None")
        py_incref(text)
    return text


def _module_function_text(o, name, part: int):
    """_builtin_text of a function of builtins; NULL without an exception for
    a function of another module, which brings its own docstring."""
    module = py_obj_getattr_maybe(o, cstr("__module__"))
    if ptr_is_null(module) != 0:
        py_clear_exception()
        return null()
    own: int = 1
    if is_tagged_int(module) == 0 and _type_of(module) == PY_TYPE_STR:
        own = strcmp(py_str_utf8(module), cstr("builtins"))
    py_decref(module)
    return _builtin_text(cstr(""), name, part) if own == 0 else null()


def _native_function_attribute(o, tag: int, name):
    """NEW ``__qualname__``, ``__objclass__``, docstring or signature of a
    builtin function or method, or the ``__module__`` None of a builtin type's
    method; NULL without an exception for anything else."""
    if tag == -4 and strcmp(name, cstr("__module__")) == 0:
        bound_to = pcc_gc_load_ptr(o, ptr_add(o, 80))
        if ptr_is_null(load_ptr(o, 16)) == 0 or ptr_is_null(bound_to) != 0:
            return null()
        bound_type = py_type_builtin(bound_to)
        py_decref(bound_type)
        if ptr_eq(bound_type, int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))) != 0:
            return null()
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    qualname: int = 1 if strcmp(name, cstr("__qualname__")) == 0 else 0
    part: int = 0
    if _cstr_is_dunder_doc(name) != 0:
        part = 2
    elif strcmp(name, cstr("__text_signature__")) == 0:
        part = 1
    elif qualname == 0 and strcmp(name, cstr("__objclass__")) != 0:
        return null()
    owner = null()
    text = load_ptr(o, 72)
    if part != 0 and (tag == -7 or tag == -9) and ptr_is_null(text) == 0:
        # The owner's name is enough: asking for the class would build int,
        # float, complex or memoryview, whose properties read this docstring
        # while the class is being built.
        owner = py_native_member_owner(o)
        if ptr_is_null(owner) == 0:
            return _builtin_text(owner, text, part)
    if tag == -7 or tag == -9:
        owner = _member_owner(o)
    elif ptr_is_null(load_ptr(o, 16)) == 0:  # made from a PyMethodDef
        return null()
    elif tag == -8:
        function = py_bound_method_function(o)
        owner = _member_owner(function)
        text = load_ptr(function, 72)
        py_decref(function)
    else:
        receiver = pcc_gc_load_ptr(o, ptr_add(o, 80))
        owner = py_native_member_owner(o)
        if part != 0 and ptr_is_null(owner) == 0 and ptr_is_null(text) == 0:
            return _builtin_text(owner, text, part)  # str.maketrans
        if part != 0 and ptr_is_null(text) == 0 and strcmp(text, cstr("__new__")) == 0:
            # A type's allocator: the text is the same for all of them.
            return _builtin_text(cstr("object"), text, part)
        if ptr_is_null(receiver) != 0:
            if part != 0 and ptr_is_null(text) == 0:
                return _module_function_text(o, text, part)
            return null()
        if is_tagged_int(receiver) == 0 and _type_of(receiver) == PY_TYPE_CLASS:
            owner = receiver
        else:
            owner = py_type_builtin(receiver)
            py_decref(owner)  # the receiver keeps its class
            if ptr_eq(owner, int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))) != 0:
                if part != 0 and ptr_is_null(text) == 0:
                    return _builtin_text(cstr(""), text, part)
                return null()
    if ptr_is_null(owner) != 0 or ptr_is_null(text) != 0:
        return null()
    if part != 0:
        return _builtin_text(load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET), text, part)
    if qualname == 0:
        py_incref(owner)
        return owner
    result = py_obj_getattr(owner, cstr("__qualname__"))
    dotted = py_str_new(cstr("."), 1)
    tail = py_str_new(text, strlen(text))
    if ptr_is_null(result) == 0:
        joined = py_str_concat(result, dotted)
        py_decref(result)
        result = joined
    if ptr_is_null(result) == 0:
        joined = py_str_concat(result, tail)
        py_decref(result)
        result = joined
    py_decref(dotted)
    py_decref(tail)
    return result


def _execution_attribute(o, name, created, running, suspended, closed, state: int, descriptor, body):
    """A NEW state attribute of ``o``, a generator or coroutine, or NULL.
    ``name`` is without its ``gi_`` or ``cr_``: running, suspended, state,
    code, frame, and yieldfrom or await. ``state`` is 0 created, 1 running, 2
    suspended or 3 closed; ``descriptor`` describes the function
    (py_code_object), and ``body`` is the generator that runs it, or NULL."""
    truth: int = -1
    if strcmp(name, cstr("running")) == 0:
        truth = 1 if state == 1 else 0
    elif strcmp(name, cstr("suspended")) == 0:
        truth = 1 if state == 2 else 0
    if truth >= 0:
        flag = global_load_ptr("py_False")
        if truth == 1:
            flag = global_load_ptr("py_True")
        py_incref(flag)
        return flag
    if strcmp(name, cstr("state")) == 0:
        text = created
        if state == 1:
            text = running
        elif state == 2:
            text = suspended
        elif state == 3:
            text = closed
        return py_str_new(text, strlen(text))
    none = global_load_ptr("py_None")
    if strcmp(name, cstr("frame")) == 0:
        if state == 3:
            py_incref(none)
            return none
        if ptr_is_null(descriptor) != 0:
            return null()
        if state == 1:
            frame = py_frame_running(body)
            if ptr_is_null(frame) == 0 or py_err_occurred() != 0:
                return frame
            # Another thread runs it, and only that one can read its records.
            # The line is that of its last suspension, or the first one.
        return py_frame_suspended(descriptor, 0 if state == 0 else py_gen_line(body), o)
    waits_for = cstr("yieldfrom") if ptr_eq(body, o) != 0 else cstr("await")
    if strcmp(name, waits_for) == 0:
        found = py_gen_delegate(body) if state == 2 else null()
        if ptr_is_null(found) != 0 and py_err_occurred() == 0:
            py_incref(none)
            return none
        return found
    if ptr_is_null(descriptor) == 0 and strcmp(name, cstr("code")) == 0:
        return py_code_of(descriptor)
    return null()


def _getattr_missing(o, name, fallback):
    # Only a proven ordinary lookup miss can select this already-evaluated
    # Python object. A user exception or a broken producer's bare NULL
    # still goes through the existing result/error contract.
    if py_err_occurred() == 0:
        special = _builtin_type_special(o, name)
        if ptr_is_null(special) == 0 or py_err_occurred() != 0:
            return special
    if ptr_is_null(fallback) != 0:
        return _raise_attribute_error(o, name)
    if py_err_occurred() != 0:
        return null()
    pcc_class_attr_res_note_missing(o, name)
    py_incref(fallback)
    return fallback


@c_abi_export("py_obj_getattr")
def py_obj_getattr(o, name):
    return pcc_obj_getattr_by_record(o, name, null())


@c_abi_export("pcc_obj_getattr_by_record")
def pcc_obj_getattr_by_record(o, name, site):
    """`o.name` for py_obj_getattr_at (py_class.py), whose site has another
    record, or for no site."""
    result = pcc_class_attr_load_at(o, name, null(), null(), site)
    if ptr_is_null(result) == 0:
        return result
    result = _py_obj_getattr_impl(o, name, null())
    if ptr_is_null(result) != 0:
        # The error can come from a __getattr__ or a property.
        _attribute_error_context(o, name)
    return result


@c_abi_export("py_obj_getattr_with_default")
def py_obj_getattr_with_default(o, fallback, name):
    result = pcc_class_attr_load_alone(o, name, null(), fallback)
    if ptr_is_null(result) == 0:
        return result
    return _py_obj_getattr_impl(o, name, fallback)


def _c_attribute_or_fallback(result, fallback):
    """What C code answered; its AttributeError gives way to the default of a
    three-argument getattr."""
    if ptr_is_null(result) == 0 or ptr_is_null(fallback) != 0:
        return result
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:  # AttributeError
        return result
    py_clear_exception()
    py_incref(fallback)
    return fallback


def _answers_dunder_class(o) -> int:
    """Whether ``o.__class__`` has to be looked up like another attribute."""
    if is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    return pcc_class_answers_dunder_class(pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)))


def _py_obj_getattr_impl(o, name, fallback):
    if ptr_is_null(o) != 0:
        return _raise_attribute_error(o, name)
    if ptr_is_null(name) != 0:
        return _raise_attribute_error(o, name)
    if _cstr_is_dunder_class(name) != 0 and _answers_dunder_class(o) == 0:
        return py_type_builtin(o)
    if is_tagged_int(o) != 0:
        result = py_number_getattr(o, name, PY_TYPE_INT)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)

    tag: int = load_i32(o, 8)
    # The log function's own first test, made here: with the log off (the
    # common case) no call is made.
    if atomic_load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0, "relaxed") != 0:
        pcc_diagnostics_runtime_log_event_code(7, 5, tag, 0, o)

    # A pcc instance is never a C-API type object, list, lock or str, so the
    # hooks below cannot answer for it; C-extension objects carry tags from
    # PY_TYPE_CEXT_TAG_BASE up and keep the full walk.
    if tag == PY_TYPE_INSTANCE or (
        tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE
    ):
        result = py_instance_getattr(o, name)
        if ptr_is_null(result) == 0:
            return result
        if py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)

    if tag == PY_TYPE_MEMORYVIEW:
        result = py_memoryview_getattr(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result

    if tag == PY_TYPE_PROPERTY:
        field_offset: int = -1
        if strcmp(name, cstr("fget")) == 0:
            field_offset = PYPROPERTYOBJECT_FGET_OFFSET
        elif strcmp(name, cstr("fset")) == 0:
            field_offset = PYPROPERTYOBJECT_FSET_OFFSET
        elif strcmp(name, cstr("fdel")) == 0:
            field_offset = PYPROPERTYOBJECT_FDEL_OFFSET
        if field_offset >= 0:
            return _property_accessor_get(o, field_offset)
        if strcmp(name, cstr("__doc__")) == 0:
            return py_property_doc(o)
        if strcmp(name, cstr("__name__")) == 0:
            getter = pcc_gc_load_ptr(o, ptr_add(o, PYPROPERTYOBJECT_FGET_OFFSET))
            if ptr_is_null(getter) == 0:
                found = py_obj_getattr_maybe(getter, name)
                if ptr_is_null(found) == 0 or py_err_occurred() != 0:
                    return found

    if tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD:
        func_offset: int = PYSTATICMETHODOBJECT_FUNC_OFFSET
        if tag == PY_TYPE_CLASSMETHOD:
            func_offset = PYCLASSMETHODOBJECT_FUNC_OFFSET
        if strcmp(name, cstr("__func__")) == 0 or strcmp(name, cstr("__wrapped__")) == 0:
            func = pcc_gc_load_ptr(o, ptr_add(o, func_offset))
            py_incref(func)
            return func
        if _names_contain(cstr(" __module__ __name__ __qualname__ __doc__ __annotations__ __annotate__ "), name) != 0:
            # CPython copies these from the function when it wraps it.
            wrapped = pcc_gc_load_ptr(o, ptr_add(o, func_offset))
            py_incref(wrapped)
            copied = py_obj_getattr(wrapped, name)
            py_decref(wrapped)
            return copied

    if tag == PY_TYPE_PROPERTY or tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD:
        if strcmp(name, cstr("__isabstractmethod__")) == 0:
            abstract: int = py_value_is_abstract(o)
            return null() if abstract < 0 else py_bool_from_bit(abstract)
        protocol_method = py_descriptor_protocol_method(o, name)
        if ptr_is_null(protocol_method) == 0 or py_err_occurred() != 0:
            return protocol_method

    type_attr = pcc_capi_type_object_getattr(o, name)
    if ptr_is_null(type_attr) == 0 or py_err_occurred() != 0:
        return _c_attribute_or_fallback(type_attr, fallback)

    builtin_attr = pcc_capi_builtin_object_getattr(o, name)
    if ptr_is_null(builtin_attr) == 0 or py_err_occurred() != 0:
        return builtin_attr

    if pcc_capi_is_cext_type_tag(tag) != 0:
        result = pcc_capi_cext_object_getattr(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return _c_attribute_or_fallback(result, fallback)
        return _getattr_missing(o, name, fallback)

    if tag == PY_TYPE_THREAD_LOCK or tag == PY_TYPE_THREAD_RLOCK:
        if _cstr_is_dunder_enter(name) != 0:
            return _py_lock_context_bound(o, 0)
        if _cstr_is_dunder_exit(name) != 0:
            return _py_lock_context_bound(o, 1)
        if _cstr_is_acquire(name) != 0:
            return _py_lock_method_bound(o, 0)
        if _cstr_is_release(name) != 0:
            return _py_lock_method_bound(o, 1)
        if strcmp(name, cstr("locked")) == 0:
            return _py_lock_method_bound(o, 2)
    if (
        tag == PY_TYPE_THREAD_SEMAPHORE
        or tag == PY_TYPE_THREAD_EVENT
        or tag == PY_TYPE_THREAD_CONDITION
        or tag == PY_TYPE_THREAD
    ):
        sync_method = _py_sync_method_bound(o, tag, name)
        if ptr_is_null(sync_method) == 0:
            return sync_method
    if _is_sync_tag(tag) != 0:
        # What the object does not do itself comes from its class.
        result = py_threading_member(o, name)
        if ptr_is_null(result) == 0:
            return result
        cls = py_threading_class_of(o)
        if ptr_is_null(cls) == 0:
            result = pcc_class_bind_member(cls, o, name)
            py_decref(cls)
            if ptr_is_null(result) == 0 or py_err_occurred() != 0:
                return result
    if tag == PY_TYPE_LIST and strcmp(name, cstr("append")) == 0:
        return _py_list_append_bound(o)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX:
        # Their type namespaces carry the numeric members (py_number_members).
        result = py_number_getattr(o, name, tag)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
    if tag == PY_TYPE_SET and py_set_is_frozen(o) != 0 and _set_mutator_name(name) != 0:
        # frozenset has none of set's mutators.
        return _getattr_missing(o, name, fallback)
    if _cstr_is_pop(name) != 0:
        if tag == PY_TYPE_LIST:  # PY_TYPE_LIST
            return _py_list_pop_bound(o)
        if tag == PY_TYPE_DICT:  # PY_TYPE_DICT
            return _py_dict_pop_bound(o)
        if tag == PY_TYPE_SET:  # PY_TYPE_SET
            return _py_set_pop_bound(o)
    if (tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_SET
            or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY
            or tag == PY_TYPE_ITER or tag == PY_TYPE_GEN):
        bound_operation: int = _bound_method_operation(tag, name)
        if bound_operation != 0:
            return _py_bound_method(o, bound_operation)
        if tag == PY_TYPE_ITER and strcmp(name, cstr("__length_hint__")) == 0:
            kind_class = _iter_type_class(o)
            hint = null()
            if ptr_is_null(kind_class) == 0:
                hint = py_obj_getattr_maybe(kind_class, name)
                py_decref(kind_class)
            if ptr_is_null(hint) != 0:
                return _getattr_missing(o, name, fallback)
            bound_hint = py_instance_bind_method(hint, o, null())
            py_decref(hint)
            return bound_hint
        if tag == PY_TYPE_DICT and strcmp(name, cstr("fromkeys")) == 0:
            dict_type = py_type_builtin(o)
            fromkeys = py_class_getattr(dict_type, name)
            py_decref(dict_type)
            return fromkeys

    if tag == PY_TYPE_STR:
        result = py_str_getattr(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result

    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        result = py_bytes_getattr(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result

    if tag == PY_TYPE_TUPLE:
        if _cstr_is_dunder_doc(name) != 0:
            owner = py_type_builtin(o)
            result = py_class_getattr(owner, name)
            py_decref(owner)
            return result
        result = py_tuple_getattr(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)

    if _is_instance_tag(tag) != 0:
        result = py_instance_getattr(o, name)
        if ptr_is_null(result) == 0:
            return result
        if py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        unbound = _builtin_type_unbound_method(o, name)
        if ptr_is_null(unbound) == 0 or py_err_occurred() != 0:
            return unbound
        result = py_class_getattr(o, name)
        if ptr_is_null(result) == 0:
            pcc_class_attr_res_note_class_read(o, name)
            return result
        if py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_FUNC:  # PY_TYPE_FUNC
        if load_i8(name, 0) == 95 and load_i8(name, 1) == 95:
            native_tag: int = _func_type_tag(o)
            if native_tag != PY_TYPE_FUNC and native_tag != -5:
                if _native_function_lacks(native_tag, name) != 0:
                    return _getattr_missing(o, name, fallback)
                native_value = _native_function_attribute(o, native_tag, name)
                if ptr_is_null(native_value) == 0 or py_err_occurred() != 0:
                    return native_value
        if _cstr_is_dunder_dict(name) != 0:
            owner = null()
            if py_func_kind(o) == 2:
                owner = py_bound_method_function(o)
            if ptr_is_null(owner) == 0:
                attrs = py_obj_getattr(owner, name)
                py_decref(owner)
                return attrs
            attrs = _func_attribute_dict(o, 1)
            if ptr_is_null(attrs) == 0:
                py_incref(attrs)
            return attrs
        if _func_own_member(name) != 0:
            attrs = _func_member_dict(o, 0)
        else:
            attrs = _func_attribute_dict(o, 0)
        if ptr_is_null(attrs) == 0:
            key = _function_attribute_key(name)
            if ptr_is_null(key) != 0:
                return null()
            value = py_dict_get(attrs, key)
            py_decref(key)
            if ptr_is_null(value) == 0:
                return value
        value = py_func_definition_name(o, name)
        if ptr_is_null(value) == 0 or py_err_occurred() != 0:
            return value
        if strcmp(name, cstr("__get__")) == 0:
            func_tag: int = _func_type_tag(o)
            if func_tag == -4 or func_tag == -8:
                return _getattr_missing(o, name, fallback)
            return _py_bound_method(o, _BOUND_METHOD_FUNCTION_GET)
        if _cstr_is_dunder_self(name) == 0 and py_func_kind(o) == 2 and _names_contain(
            _object_member_names(),
            name,
        ) == 0:
            # A bound method answers __self__, __func__ and what every object
            # has itself, and every other attribute from its function, as
            # CPython's method type does: __module__, __qualname__, __code__,
            # __doc__ ...
            original = py_bound_method_function(o)
            if ptr_is_null(original) == 0:
                if strcmp(name, cstr("__func__")) == 0:
                    return original
                forwarded = py_obj_getattr(original, name)
                py_decref(original)
                return forwarded
        func_name = load_ptr(o, 72)
        if (
            _cstr_is_dunder_name(name) != 0
            or _cstr_is_dunder_qualname(name) != 0
        ) and ptr_is_null(func_name) == 0:
            return py_str_new(func_name, strlen(func_name))
        if _cstr_is_dunder_code(name) != 0:
            code = py_func_get_code_metadata(o)
            if ptr_is_null(code) == 0 or py_err_occurred() != 0:
                return code
        if _cstr_is_dunder_defaults(name) != 0:
            defaults = py_func_get_defaults_metadata(o)
            if ptr_is_null(defaults) == 0 or py_err_occurred() != 0:
                return defaults
        if strcmp(name, cstr("__kwdefaults__")) == 0:
            defaults = py_func_get_kwdefaults_metadata(o)
            if ptr_is_null(defaults) == 0 or py_err_occurred() != 0:
                return defaults
        if strcmp(name, cstr("__globals__")) == 0:
            namespace = py_func_globals(o)
            if ptr_is_null(namespace) == 0 or py_err_occurred() != 0:
                return namespace
        if strcmp(name, cstr("__closure__")) == 0:
            return _func_closure(o, name, fallback)
        if ptr_is_null(load_ptr(o, 16)) == 0:  # made from a PyMethodDef
            if _cstr_is_dunder_doc(name) != 0:
                return pcc_capi_function_text(o, 0)
            if strcmp(name, cstr("__text_signature__")) == 0:
                return pcc_capi_function_text(o, 1)
        elif strcmp(name, cstr("__text_signature__")) == 0 and _func_type_tag(o) == -4:
            text_signature = py_func_text_signature(o)
            if ptr_is_null(text_signature) == 0 or py_err_occurred() != 0:
                return text_signature
        if _cstr_is_dunder_doc(name) != 0:
            none = global_load_ptr("py_None")
            py_incref(none)
            return none
        if py_annotations_name(name) != 0:
            return py_annotations_missing(_func_member_dict(o, 1), name)
        if strcmp(name, cstr("__type_params__")) == 0 and _func_type_tag(o) == PY_TYPE_FUNC:
            return py_tuple_new(0)
        if _cstr_is_dunder_self(name) != 0:
            if ptr_is_null(load_ptr(o, 16)) == 0:
                self_obj = pcc_gc_load_ptr(o, ptr_add(o, 24))
            else:
                self_obj = pcc_gc_load_ptr(o, ptr_add(o, 80))
            if ptr_is_null(self_obj) == 0:
                py_incref(self_obj)
                return self_obj
            if py_func_kind(o) == 1:
                self_obj = _builtin_function_self(o)
                if ptr_is_null(self_obj) == 0 or py_err_occurred() != 0:
                    return self_obj
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_WEAKREF:
        result = py_weakref_getattr(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_GEN:
        if _cstr_is_send(name) != 0:
            return py_coroutine_bound_method(o, 0)
        gen_qualname = py_gen_qualname(o)
        if ptr_is_null(gen_qualname) == 0:
            # __qualname__ is the generator function's (outer.<locals>.gen);
            # __name__ is its last dotted part.
            if strcmp(name, cstr("__qualname__")) == 0:
                return py_str_new(gen_qualname, strlen(gen_qualname))
            if strcmp(name, cstr("__name__")) == 0:
                gen_name = _cstr_after_last_dot(gen_qualname)
                return py_str_new(gen_name, strlen(gen_name))
        if strcmp(name, cstr("throw")) == 0:
            return py_coroutine_bound_method(o, 1)
        if strcmp(name, cstr("close")) == 0:
            return py_coroutine_bound_method(o, 2)
        if strncmp(name, cstr("gi_"), 3) == 0:
            # Word 40 holds the done and running bits, word 32 the resume
            # index (py_gen.py).
            bits: int = load_i64(o, 40)
            gen_state: int = 0
            if (bits & 2) != 0:
                gen_state = 1
            elif (bits & 1) != 0:
                gen_state = 3
            elif py_gen_state(o) != 0:
                gen_state = 2
            found = _execution_attribute(
                o, ptr_add(name, 3), cstr("GEN_CREATED"), cstr("GEN_RUNNING"), cstr("GEN_SUSPENDED"),
                cstr("GEN_CLOSED"), gen_state, py_gen_code(o), o)
            if ptr_is_null(found) == 0 or py_err_occurred() != 0:
                return found
    if tag == PY_TYPE_COROUTINE:  # PY_TYPE_COROUTINE
        result = null()
        if _cstr_is_dunder_class(name) != 0:
            result = py_coroutine_class()
        elif _cstr_is_send(name) != 0:
            return py_coroutine_bound_method(o, 0)
        elif strcmp(name, cstr("throw")) == 0:
            return py_coroutine_bound_method(o, 1)
        elif strcmp(name, cstr("close")) == 0:
            return py_coroutine_bound_method(o, 2)
        elif strcmp(name, cstr("__await__")) == 0:
            return py_coroutine_bound_method(o, 3)
        elif strcmp(name, cstr("__qualname__")) == 0:
            coro_name = load_ptr(o, 16)
            return py_str_new(coro_name, strlen(coro_name))
        elif strcmp(name, cstr("__name__")) == 0:
            coro_name = _cstr_after_last_dot(load_ptr(o, 16))
            return py_str_new(coro_name, strlen(coro_name))
        elif strncmp(name, cstr("cr_"), 3) == 0:
            # Word 60: 1 done, 0 and -1 new, -2 suspended, -3 running; word 56
            # is set once it is closed (py_coroutine.py).
            word: int = load_i32(o, 60)
            coro_state: int = 0
            if word == -3:
                coro_state = 1
            elif word == 1 or load_i32(o, 56) != 0:
                coro_state = 3
            elif word == -2:
                coro_state = 2
            found = _execution_attribute(
                o, ptr_add(name, 3), cstr("CORO_CREATED"), cstr("CORO_RUNNING"), cstr("CORO_SUSPENDED"),
                cstr("CORO_CLOSED"), coro_state, load_ptr(o, 64), py_coroutine_body(o))
            if ptr_is_null(found) == 0 or py_err_occurred() != 0:
                return found
            if strcmp(name, cstr("cr_origin")) == 0:
                # Origins are not recorded (sys.set_coroutine_origin_tracking_depth).
                result = global_load_ptr("py_None")
        if ptr_is_null(result) == 0:
            py_incref(result)
            return result
        if py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_CONTINUATION:
        result = null()
        if _cstr_is_dunder_class(name) != 0:
            result = py_continuation_class()
        if ptr_is_null(result) == 0:
            py_incref(result)
            return result
        if py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_FILE:
        result = py_file_getattr(o, name)
        if ptr_is_null(result) != 0 and py_err_occurred() == 0 and load_i8(name, 0) == 95 and load_i8(name, 1) != 95:
            # _checkClosed and its like are functions of the _io module's class.
            result = pcc_class_bind_member(_file_class(py_file_type_kind(o)), o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        return _getattr_missing(o, name, fallback)
    if tag == PY_TYPE_EXC:  # PY_TYPE_EXC
        if _cstr_is_args(name) != 0:
            return py_exc_get_args(o)
        os_field: int = _os_error_attribute_index(name)
        if (load_i32(o, 12) & PY_FLAG_EXC_OS_PAYLOAD) != 0:
            if os_field >= 0:
                return _os_error_field(o, os_field, fallback)
        elif os_field > 0 and _is_os_error(o) != 0:
            return _os_error_field(o, os_field, fallback)
        if (load_i32(o, 12) & PY_FLAG_EXC_UNICODE_PAYLOAD) != 0:
            field: int = _unicode_error_attribute_index(name)
            if field >= 0:
                return py_unicode_error_get_field(o, field)
        result = null()
        if _cstr_is_dunder_class(name) != 0:
            result = pcc_gc_load_ptr(o, ptr_add(o, 16))
        elif _cstr_is_dunder_cause(name) != 0:
            result = pcc_gc_load_ptr(o, ptr_add(o, 32))
            if ptr_is_null(result) != 0:
                result = global_load_ptr("py_None")
        elif _cstr_is_dunder_context(name) != 0:
            result = pcc_gc_load_ptr(o, ptr_add(o, 40))
            if ptr_is_null(result) != 0:
                result = global_load_ptr("py_None")
        elif strcmp(name, cstr("__suppress_context__")) == 0:
            o = o
            suppressed: int = atomic_load_i32(o, 12, "relaxed") & PY_FLAG_EXC_SUPPRESS_CONTEXT
            return py_bool_from_bit(1 if suppressed != 0 else 0)
        elif strcmp(name, cstr("__traceback__")) == 0:
            # A NEW reference already (built from the frame records).
            return py_exc_traceback_object(o)
        elif _exc_member_name(o, name) != 0:
            # ImportError's name, path, name_from and msg (numpy's `_core`
            # re-init recovery reads msg), AttributeError's name and obj,
            # NameError's name, SyntaxError's msg, lineno and the like,
            # StopIteration's value and SystemExit's code: members, ahead of
            # the instance dict. Any other exception's ``name`` or ``value``
            # is a dict attribute.
            return _exc_member_get(o, name, py_exc_member_family(o), 1)
        if ptr_is_null(result) == 0:
            py_incref(result)
            return result
        if py_err_occurred() != 0:
            return result
        # The instance dict, ahead of the non-data native members.
        if _cstr_is_dunder_dict(name) != 0:
            return py_exc_dict(o, 1)
        result = _exc_dict_lookup(o, name)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        # The builtin exception classes' native members (BaseException.__str__,
        # add_note, ...), bound to this exception.
        member = py_builtin_exception_member(o, name)
        if ptr_is_null(member) == 0 or py_err_occurred() != 0:
            return member
        return _getattr_missing(o, name, fallback)
    return _getattr_missing(o, name, fallback)


def _exc_state_member(name) -> int:
    """BaseException's data members: 1 __cause__, 2 __context__,
    3 __suppress_context__, 4 __traceback__, 5 args; 0 for any other name."""
    if _cstr_is_args(name) != 0:
        return 5
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return 0
    if _cstr_is_dunder_cause(name) != 0:
        return 1
    if _cstr_is_dunder_context(name) != 0:
        return 2
    if strcmp(name, cstr("__suppress_context__")) == 0:
        return 3
    if strcmp(name, cstr("__traceback__")) == 0:
        return 4
    return 0


@c_abi_export("py_exc_state_attr")
def py_exc_state_attr(exc, name):
    """``exc.<name>`` for BaseException's args, __cause__, __context__,
    __suppress_context__ and __traceback__ on a user exception instance, a
    NEW reference; NULL with no exception set for any other name. They are
    read from the instance's state object; an instance made without one
    has their defaults."""
    member: int = _exc_state_member(name)
    if member == 0:
        if py_exc_has_member(exc, name) == 0:
            return null()
        # A member of ImportError, OSError, StopIteration and the like. Their
        # __init__ sets it: an instance whose own __init__ does not call that
        # one reads None, whatever its arguments are.
        family: int = py_exc_member_family(exc)
        state = py_exc_state(exc)
        if ptr_is_null(state) == 0:
            if family == 14:
                return py_os_error_get_field(state, py_os_error_member(name))
            return _exc_member_get(state, name, family, 0)
        if family == 14 and py_os_error_member(name) == 5:
            py_raise_owned(py_exc_new(6, name))
            return null()
        result = global_load_ptr("py_None")
        py_incref(result)
        return result
    state = py_exc_state(exc)
    if ptr_is_null(state) == 0:
        return py_obj_getattr(state, name)
    if member == 5:
        return py_tuple_new(0)
    result = global_load_ptr("py_None")
    if member == 3:
        result = global_load_ptr("py_False")
    py_incref(result)
    return result


@c_abi_export("py_exc_state_setattr")
def py_exc_state_setattr(exc, name, v) -> int:
    """Assign ``v`` to, or with NULL ``v`` delete, BaseException's args,
    __cause__, __context__, __suppress_context__ or __traceback__ on
    ``exc``, a builtin exception object or a user exception instance: 0
    when done, -1 with an exception set, -2 for any other name. CPython's
    getset rules: args takes tuple(v); a cause or context is None or an
    exception, and setting the cause also suppresses the context; the
    suppress flag takes a bool; a traceback is a traceback object or None
    (None drops the recorded frames); none of them can be deleted."""
    member: int = _exc_state_member(name)
    if member == 0:
        if py_exc_has_member(exc, name) == 0:
            return -2
        # A member of ImportError, StopIteration and the like takes any
        # value (OSError's characters_written an int); deleting one unsets it.
        member = 6
    if ptr_is_null(v) != 0 and member != 6:
        if member == 3:
            py_raise_owned(py_exc_new(3, cstr("can't delete numeric/char attribute")))
            return -1
        message = stack_alloc(64)
        pos: int = _cstr_append(message, 0, name)
        pos = _cstr_append(message, pos, cstr(" may not be deleted"))
        store_i8(message, pos, 0)
        py_raise_owned(py_exc_new(3, message))
        return -1
    none = global_load_ptr("py_None")
    if member == 1 or member == 2:
        if ptr_eq(v, none) == 0 and ptr_is_null(py_exc_state(v)) != 0:
            base = py_exc_builtin_class(0)  # PY_EXC_BASE
            if ptr_is_null(base) != 0 or py_isinstance(v, base) == 0:
                if py_err_occurred() != 0:
                    return -1
                if member == 1:
                    py_raise_owned(py_exc_new(3, cstr("exception cause must be None or derive from BaseException")))
                else:
                    py_raise_owned(py_exc_new(3, cstr("exception context must be None or derive from BaseException")))
                return -1
    elif member == 3:
        if ptr_eq(v, global_load_ptr("py_True")) == 0 and ptr_eq(v, global_load_ptr("py_False")) == 0:
            py_raise_owned(py_exc_new(3, cstr("attribute value type must be bool")))
            return -1
    elif member == 4 and ptr_eq(v, none) == 0 and py_exc_is_traceback(v) == 0:
        py_raise_owned(py_exc_new(3, cstr("__traceback__ must be a traceback or None")))
        return -1
    # A user exception instance made without its state object (a copy)
    # gets one; the allocation can move both operands.
    roots = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(roots, 0, exc)
    store_ptr(roots, C_POINTER_SIZE, v)
    pcc_gc_frame_enter(global_addr("pcc_exc_state_setattr_borrowed_map"), roots)
    rc: int = py_exc_state_ensure_slot(roots)
    state = py_exc_state(load_ptr(roots, 0))
    v = load_ptr(roots, C_POINTER_SIZE)
    if rc >= 0 and ptr_is_null(state) != 0:
        rc = -2
    if rc == 0:
        value = v
        if ptr_eq(value, none) != 0:
            value = null()
        if member == 5:
            # A builtin exception object reads value, code, msg and the like
            # from its arguments until something sets them, but they are what
            # __init__ was given: later arguments leave them alone.
            if ptr_eq(state, load_ptr(roots, 0)) != 0:
                _exc_keep_members(state, py_exc_member_family(state))
                state = py_exc_state(load_ptr(roots, 0))
                v = load_ptr(roots, C_POINTER_SIZE)
            rc = py_exc_set_args(state, v)
        elif member == 1:
            py_exc_set_cause(state, value)
        elif member == 2:
            py_exc_set_context(state, value)
        elif member == 3:
            if ptr_eq(v, global_load_ptr("py_True")) != 0:
                atomic_rmw_i32("or", state, 12, PY_FLAG_EXC_SUPPRESS_CONTEXT, "relaxed")
            else:
                atomic_rmw_i32("and", state, 12, ~PY_FLAG_EXC_SUPPRESS_CONTEXT, "relaxed")
        elif member == 6:
            family: int = py_exc_member_family(load_ptr(roots, 0))
            if family == 14:
                rc = py_os_error_set_field(state, py_os_error_member(name), v)
            else:
                rc = _exc_member_store(state, name, v, family)
        elif ptr_is_null(value) != 0:
            py_exc_clear_traceback(state)
        else:
            # The records are rebuilt from the traceback object, which
            # __traceback__ then reads back.
            rc = py_exc_set_traceback(state, v)
    pcc_gc_frame_leave(roots)
    return rc


define_global_i32("pcc_exc_state_setattr_borrowed_map", -2)


@c_abi_export("py_obj_getattr_default")
def py_obj_getattr_default(o, name):
    if ptr_is_null(o) != 0:
        return _raise_attribute_error(o, name)
    if ptr_is_null(name) != 0:
        return _raise_attribute_error(o, name)
    if _cstr_is_dunder_class(name) != 0 and _answers_dunder_class(o) == 0:
        return py_type_builtin(o)
    if is_tagged_int(o) != 0:
        result = py_number_getattr(o, name, PY_TYPE_INT)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        return _raise_attribute_error(o, name)

    tag: int = load_i32(o, 8)
    pcc_diagnostics_runtime_log_event_code(7, 5, tag, 1, o)

    if pcc_capi_is_cext_type_tag(tag) != 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return null()
        result = pcc_capi_cext_object_attribute(o, key)
        py_decref(key)
        return result
    if _is_instance_tag(tag) != 0:
        result = py_instance_getattr_default(o, name)
        if ptr_is_null(result) == 0:
            return result
        if py_err_occurred() != 0:
            return result
        return _raise_attribute_error(o, name)
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        unbound = _builtin_type_unbound_method(o, name)
        if ptr_is_null(unbound) == 0 or py_err_occurred() != 0:
            return unbound
        result = py_class_getattr(o, name)
        if ptr_is_null(result) == 0:
            return result
        if py_err_occurred() != 0:
            return result
        return _raise_attribute_error(o, name)
    return py_obj_getattr(o, name)


# No-raise attribute probe for ``hasattr`` and 3-arg ``getattr``: identical
# probe order to py_obj_getattr, but a plain not-found terminal returns NULL
# WITHOUT constructing the AttributeError those callers immediately clear.
# User __getattr__ still runs and its real exceptions still surface (NULL
# with the error set).  Other tags fall back to the raising py_obj_getattr,
# whose exception the callers clear exactly as before.
@c_abi_export("py_obj_getattr_maybe")
def py_obj_getattr_maybe(o, name):
    if ptr_is_null(o) != 0:
        return null()
    if ptr_is_null(name) != 0:
        return null()
    if _cstr_is_dunder_class(name) != 0 and _answers_dunder_class(o) == 0:
        return py_type_builtin(o)
    if is_tagged_int(o) != 0:
        # Match _getattr_missing on the ordinary path, without raising for
        # an absent name. The number table leaves object members to int.
        result = py_number_getattr(o, name, PY_TYPE_INT)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
        return _builtin_type_special(o, name)

    tag: int = load_i32(o, 8)
    pcc_diagnostics_runtime_log_event_code(7, 5, tag, 2, o)

    # As in py_obj_getattr: a pcc instance is never a C-API type object or a
    # builtin the hooks below answer for.  `getattr(node, field, None)` over
    # AST nodes reaches here millions of times per native frontend worker.
    if tag == PY_TYPE_INSTANCE or (
        tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE
    ):
        # The record of a normal read can return an owned value, never
        # a cached truth bit. Re-read the field even if this type and name
        # were seen before. Missing values and hooks use the full probe.
        found = pcc_class_attr_load_alone(o, name, null(), null())
        if ptr_is_null(found) == 0:
            return found
        return py_instance_getattr(o, name)

    type_attr = pcc_capi_type_object_getattr(o, name)
    if ptr_is_null(type_attr) == 0 or py_err_occurred() != 0:
        return type_attr

    builtin_attr = pcc_capi_builtin_object_getattr(o, name)
    if ptr_is_null(builtin_attr) == 0 or py_err_occurred() != 0:
        return builtin_attr

    if pcc_capi_is_cext_type_tag(tag) != 0:
        return pcc_capi_cext_object_getattr(o, name)

    if _is_instance_tag(tag) != 0:
        return py_instance_getattr(o, name)
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        # A builtin container type's method descriptors (set.union), as
        # py_obj_getattr finds them: hasattr must agree with getattr.
        unbound = _builtin_type_unbound_method(o, name)
        if ptr_is_null(unbound) == 0 or py_err_occurred() != 0:
            return unbound
        return py_class_getattr(o, name)
    return py_obj_getattr(o, name)


@c_abi_export("py_builtin_attr_name_text")
def py_builtin_attr_name_text(name):
    """C text of a str (or str subclass) attribute name; NULL after TypeError."""
    payload = py_str_payload(name)
    if ptr_is_null(payload) == 0:
        return py_str_utf8(payload)
    message = stack_alloc(160)
    prefix = cstr("attribute name must be string, not '")
    length: int = 0
    while load_i8(prefix, length) != 0:
        store_i8(message, length, load_i8(prefix, length))
        length = length + 1
    shown = _obj_type_name_cstr(name)
    index: int = 0
    while load_i8(shown, index) != 0 and index < 100:
        store_i8(message, length, load_i8(shown, index))
        length = length + 1
        index = index + 1
    store_i8(message, length, 39)
    store_i8(message, length + 1, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


# Exact bool, int, float and str have no instance dict and their built-in
# descriptors cannot be replaced. Only remember a bit, never a bound method
# or its receiver. These keys are disjoint from getattr's records: a hit
# for hasattr says nothing about the value of the attribute.
define_global_i64_array("pcc_hasattr_keys", 0, 0, 0, 0, 0, 0, 0, 0)
_ATTR_RES_PRESENCE = 9
_attr_res_find = extern("pcc_class_attr_res_find", (c_ptr, c_ptr, c_int64), c_ptr)
_attr_res_store = extern("pcc_class_attr_res_store", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_void)
_class_attr_cache_epoch = extern("pcc_class_attr_cache_epoch", (), c_int64)


@c_abi_export("py_builtin_hasattr")
def py_builtin_hasattr(o, name) -> int:
    """hasattr(o, name): 1 or 0; -1 with any exception but AttributeError."""
    text = py_builtin_attr_name_text(name)
    if ptr_is_null(text) != 0:
        return -1
    tag: int = _type_of(o) if ptr_is_null(o) == 0 else -1
    if tag < PY_TYPE_BOOL or tag > PY_TYPE_STR:
        return _probe_attribute(o, text)
    # The native names of these types cannot include an embedded NUL.
    if py_str_byte_len(name) != strlen(text):
        return 0
    key = ptr_add(global_addr("pcc_hasattr_keys"), (tag - PY_TYPE_BOOL) * 16)
    known = _attr_res_find(key, text, _ATTR_RES_PRESENCE)
    if ptr_is_null(known) == 0:
        return load_i64(known, 16)
    epoch: int = _class_attr_cache_epoch()
    present: int = _probe_attribute(o, text)
    if present >= 0:
        _attr_res_store(key, text, _ATTR_RES_PRESENCE, present, epoch)
    return present


# The slot owns one managed object for the life of the process. A bare
# image header has no managed-pointer provenance. In particular this
# cannot be the shared empty tuple, None, or a user-supplied default.
define_global_ptr_null("pcc_hasattr_missing")
pcc_class_lookup_field_index = extern("pcc_class_lookup_field_index", (c_ptr, c_ptr), c_ptr)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)


def _hasattr_default():
    slot = global_addr("pcc_hasattr_missing")
    saved = atomic_load_i64(slot, 0, "acquire")
    if saved != 0:
        return int_to_ptr(saved)
    made = py_tuple_new(1)
    if ptr_is_null(made) != 0:
        return null()
    py_tuple_set_item(made, 0, global_load_ptr("py_None"))
    prior = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
    if prior == 0:
        return made
    py_decref(made)
    return int_to_ptr(prior)


def _probe_instance_attribute(o, text, missing):
    # _instance_lookup_rooted resolves an empty field by its class-owned
    # name. The lookup table uses the address to choose a slot and checks
    # spelling inside it. Use that same spelling for the entire operation.
    if pcc_gc_counts_alone() != 0:
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        index: int = pcc_class_lookup_field_index(cls, text)
        if index >= 0:
            py_incref(cls)
            names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
            name = load_ptr(names, index * C_POINTER_SIZE)
            answer = py_obj_getattr_with_default(o, missing, name)
            py_decref(cls)
            return answer
    return py_obj_getattr_with_default(o, missing, text)


def _probe_attribute(o, text) -> int:
    tag: int = _type_of(o) if ptr_is_null(o) == 0 else -1
    if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        # The getattr record checks the current field and instance dict
        # even on a miss. A class write invalidates its proof of absence.
        missing = _hasattr_default()
        if ptr_is_null(missing) != 0:
            return -1
        got = _probe_instance_attribute(o, text, missing)
        if ptr_eq(got, missing) != 0:
            py_decref(got)
            return 0
    else:
        got = py_obj_getattr_maybe(o, text)
    if ptr_is_null(got) == 0:
        py_decref(got)
        return 1
    if py_err_occurred() == 0:
        return 0
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0:  # AttributeError
        py_clear_exception()
        return 0
    return -1


def _unicode_error_attribute_index(name) -> int:
    if strcmp(name, cstr("args")) == 0:
        return 0
    if strcmp(name, cstr("encoding")) == 0:
        return 1
    if strcmp(name, cstr("object")) == 0:
        return 2
    if strcmp(name, cstr("start")) == 0:
        return 3
    if strcmp(name, cstr("end")) == 0:
        return 4
    if strcmp(name, cstr("reason")) == 0:
        return 5
    return -1


def _is_os_error(o) -> int:
    # A live OSError subclass guarantees its canonical base class was cached.
    # Read it without lazy class construction while operands are borrowed.
    cls = pcc_gc_load_ptr(null(), ptr_add(global_addr("py_exc_classes"), 14 * C_POINTER_SIZE))
    if ptr_is_null(cls):
        return 0
    return py_exc_matches(o, cls)


def _os_error_field(o, index: int, fallback):
    """Field ``index`` of OSError ``o``, a NEW reference. Only an unset
    characters_written raises; ``fallback`` then stands in for it."""
    value = py_os_error_get_field(o, index)
    if ptr_is_null(value) != 0 and ptr_is_null(fallback) == 0:
        py_clear_exception()
        py_incref(fallback)
        return fallback
    return value


def _os_error_attribute_index(name) -> int:
    if _cstr_is_args(name) != 0:
        return 0
    return py_os_error_member(name)


def _exc_dict_lookup(o, name):
    """``name`` in builtin exception ``o``'s instance dict, a NEW reference;
    NULL without an exception when it is not there."""
    attrs = py_exc_dict(o, 0)
    if ptr_is_null(attrs) != 0:
        return null()
    key = py_str_new(name, strlen(name))
    result = null()
    if ptr_is_null(key) == 0:
        result = py_dict_get(attrs, key)
        py_decref(key)
    py_decref(attrs)
    return result


def _exc_dict_setattr(o, name, v) -> int:
    """Store attribute ``name`` of builtin exception ``o`` in its instance
    dict, made on first use, as CPython's BaseException does; ``__dict__``
    itself takes a dict and ``__class__`` cannot change."""
    if _cstr_is_dunder_dict(name) != 0:
        if _type_of(v) != PY_TYPE_DICT:
            message = stack_alloc(96)
            pos: int = _cstr_append(message, 0, cstr("__dict__ must be set to a dictionary, not a '"))
            pos = _cstr_append(message, pos, _obj_type_name_cstr(v))
            pos = _cstr_append(message, pos, cstr("'"))
            store_i8(message, pos, 0)
            py_raise_owned(py_exc_new(3, message))
            return -1
        py_exc_replace_dict(o, v)
        return 0
    if _cstr_is_dunder_class(name) != 0:
        py_raise_owned(py_exc_new(3, cstr(
            "__class__ assignment only supported for mutable types or ModuleType subclasses")))
        return -1
    attrs = py_exc_dict(o, 1)
    if ptr_is_null(attrs) != 0:
        return -1
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        py_decref(attrs)
        return -1
    py_dict_set(attrs, key, v)
    py_decref(key)
    py_decref(attrs)
    return -1 if py_err_occurred() != 0 else 0


def _exc_dict_delattr(o, name) -> int:
    """Delete attribute ``name`` of builtin exception ``o`` from its
    instance dict: CPython's AttributeError when it is not there."""
    if _cstr_is_dunder_dict(name) != 0:
        py_raise_owned(py_exc_new(3, cstr("cannot delete __dict__")))
        return -1
    attrs = py_exc_dict(o, 0)
    rc: int = -1
    if ptr_is_null(attrs) == 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) == 0:
            rc = py_dict_del(attrs, key)
            py_decref(key)
        py_decref(attrs)
    if rc != 0 and py_err_occurred() == 0:
        _raise_attribute_error(o, name)
    return 0 if rc == 0 else -1


def _exc_keyword_member(family: int, name) -> int:
    """1 when builtin exception family ``family`` (py_exc_member_family)
    takes ``name`` by keyword: ImportError's name, path and name_from,
    AttributeError's name and obj, NameError's name. No other takes any."""
    if family != 20 and family != 6 and family != 10:
        return 0
    if strcmp(name, cstr("name")) == 0:
        return 1
    if family == 20:
        return 1 if strcmp(name, cstr("path")) == 0 or strcmp(name, cstr("name_from")) == 0 else 0
    if family == 6:
        return 1 if strcmp(name, cstr("obj")) == 0 else 0
    return 0


def _exc_member_name(o, name) -> int:
    """1 when ``name`` is a member of builtin exception object ``o``'s
    family (py_exc_has_member)."""
    return py_exc_has_member(o, name)


def _exc_member_get(o, name, family: int, from_arguments: int):
    """Member ``name`` of native exception object ``o`` of ``family``
    (py_exc_member_family), a NEW reference: the value set, else None. With
    ``from_arguments`` one not set is what the class's __init__ makes of the
    arguments: ImportError's msg, StopIteration's value, SystemExit's code
    and SyntaxError's members."""
    if family == 8 or family == 53:
        value = pcc_gc_load_ptr(o, ptr_add(o, 72))
        if ptr_is_null(value) == 0:
            py_incref(value)
            return value
    members = null()
    if family != 8 and family != 53:
        members = py_exc_members(o, 0)
    if ptr_is_null(members) == 0:
        key = py_str_new(name, strlen(name))
        result = null()
        if ptr_is_null(key) == 0:
            result = py_dict_get(members, key)
            py_decref(key)
        py_decref(members)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
    if from_arguments != 0:
        if family == 49:
            return py_syntax_error_argument(o, name)
        if family == 8:
            return py_exc_get_legacy_value(o)  # the first argument
    result = global_load_ptr("py_None")
    if from_arguments != 0 and (family == 53 or _cstr_is_msg(name) != 0):
        # The slot holds the one argument, or the tuple of more, which is
        # SystemExit's code then.
        message = pcc_gc_load_ptr(o, ptr_add(o, 24))
        if ptr_is_null(message) == 0 and (family == 53 or (load_i32(o, 12) & PY_FLAG_EXC_ARGS_TUPLE) == 0):
            result = message
    py_incref(result)
    return result


def _exc_first_argument_member(family: int):
    """The member the __init__ of ``family`` takes from the arguments (the
    first of SyntaxError's), or NULL."""
    if family == 8:
        return cstr("value")
    if family == 53:
        return cstr("code")
    if family == 20 or family == 49:
        return cstr("msg")
    return null()


def _exc_details_member(index: int):
    """SyntaxError's members that its second argument holds."""
    if index == 0:
        return cstr("filename")
    if index == 1:
        return cstr("lineno")
    if index == 2:
        return cstr("offset")
    if index == 3:
        return cstr("text")
    if index == 4:
        return cstr("end_lineno")
    return cstr("end_offset")


def _exc_keep_member(o, name, family: int) -> None:
    value = _exc_member_get(o, name, family, 1)
    if ptr_is_null(value) == 0:
        _exc_member_store(o, name, value, family)
        py_decref(value)


def _exc_keep_members(o, family: int) -> None:
    """Set the members builtin exception object ``o`` reads from its
    arguments, so that they outlive them."""
    name = _exc_first_argument_member(family)
    if ptr_is_null(name) != 0:
        return
    _exc_keep_member(o, name, family)
    if family == 49:
        index: int = 0
        while index < 6:
            _exc_keep_member(o, _exc_details_member(index), family)
            index = index + 1


# The operands of py_exc_init: borrowed, and re-read after every store, which
# can move them.
_EXC_INIT_RECEIVER = 0
_EXC_INIT_ARGS = 1
_EXC_INIT_KWARGS = 2
_EXC_INIT_SLOT_COUNT = 3
define_global_i32("pcc_exc_init_borrowed_map", -3)


def _exc_init_state(slots):
    return py_exc_state(load_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE))


def _exc_init_keyword(slots, name, family: int) -> int:
    """Set member ``name`` from the keywords, or unset it without one."""
    kwargs = load_ptr(slots, _EXC_INIT_KWARGS * C_POINTER_SIZE)
    value = null()
    if ptr_is_null(kwargs) == 0 and _type_of(kwargs) == PY_TYPE_DICT and py_dict_len(kwargs) != 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return -1
        value = py_dict_get(kwargs, key)
        py_decref(key)
        if ptr_is_null(value) != 0 and py_err_occurred() != 0:
            return -1
    state = _exc_init_state(slots)
    if ptr_is_null(value) != 0:
        # A new exception has no members to unset.
        if ptr_is_null(pcc_gc_load_ptr(state, ptr_add(state, 72))) != 0:
            return 0
        return _exc_member_store(state, name, null(), family)
    rc: int = _exc_member_store(state, name, value, family)
    py_decref(value)
    return rc


def _exc_init_keywords(slots, family: int) -> int:
    rc: int = _exc_init_keyword(slots, cstr("name"), family)
    if rc == 0 and family == 6:
        rc = _exc_init_keyword(slots, cstr("obj"), family)
    if rc == 0 and family == 20:
        rc = _exc_init_keyword(slots, cstr("path"), family)
    if rc == 0 and family == 20:
        rc = _exc_init_keyword(slots, cstr("name_from"), family)
    return rc


def _exc_init_arguments(slots, family: int) -> int:
    """Set the members the __init__ of ``family`` takes from the arguments."""
    args = load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE)
    count: int = py_tuple_len(args)
    value = null()
    if family == 53 and count > 1:
        value = args
        py_incref(value)
    elif count == 1 or (count > 1 and family != 20):
        value = py_tuple_get(args, 0)
    elif family == 53 or family == 49:
        return 0  # SystemExit() and SyntaxError() leave code and msg alone
    else:
        value = global_load_ptr("py_None")
        py_incref(value)
    if ptr_is_null(value) != 0:
        return -1
    rc: int = _exc_member_store(_exc_init_state(slots), _exc_first_argument_member(family), value, family)
    py_decref(value)
    index: int = 0
    while family == 49 and count == 2 and index < 6 and rc == 0:
        value = py_syntax_error_argument(_exc_init_state(slots), _exc_details_member(index))
        rc = -1
        if ptr_is_null(value) == 0:
            rc = _exc_member_store(_exc_init_state(slots), _exc_details_member(index), value, family)
            py_decref(value)
        index = index + 1
    return rc


def _os_error_new_did_init(exc) -> int:
    """Whether OSError.__new__ sets the fields of ``exc``, so that
    OSError.__init__ does nothing. It leaves them to __init__ only when the
    program's class has an __init__ of its own and no __new__."""
    if load_i32(exc, 8) == PY_TYPE_EXC:
        return 1
    cls = pcc_gc_load_ptr(exc, ptr_add(exc, PYINSTANCEOBJECT_CLS_OFFSET))
    if py_class_exception_override(cls, cstr("__init__")) == 0:
        return 1
    return py_class_exception_override(cls, cstr("__new__"))


def _exc_init_slots(slots, family: int) -> int:
    rc: int = py_exc_state_ensure_slot(ptr_add(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE))
    if rc != 0:
        return -1 if rc < 0 else -2
    if family == 14:
        # The state holds the fields, args among them.
        return py_os_error_init(_exc_init_state(slots), load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE))
    rc = py_exc_state_setattr(load_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE), cstr("args"),
                              load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE))
    if rc == 0 and (family == 20 or family == 6 or family == 10):
        rc = _exc_init_keywords(slots, family)
    if rc == 0 and ptr_is_null(_exc_first_argument_member(family)) == 0:
        rc = _exc_init_arguments(slots, family)
    return rc


@c_abi_export("py_exc_init")
def py_exc_init(exc, family: int, args, kwargs) -> int:
    """``E.__init__(exc, *args, **kwargs)`` of a builtin exception class: that
    of member family ``family`` (py_exc_member_family), or BaseException's
    for 0. 0 when done, -1 with an exception set, -2 when ``exc`` keeps no
    exception state. ``args`` is a tuple; ``kwargs`` a dict, None or NULL."""
    if family == 14 and _os_error_new_did_init(exc) != 0:
        return 0
    if _exc_check_keywords(family, _obj_type_name_cstr(exc), kwargs) != 0:
        return -1
    slots = stack_alloc(_EXC_INIT_SLOT_COUNT * C_POINTER_SIZE)
    store_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE, exc)
    store_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE, args)
    store_ptr(slots, _EXC_INIT_KWARGS * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_exc_init_borrowed_map"), slots)
    rc: int = _exc_init_slots(slots, family)
    pcc_gc_frame_leave(slots)
    return rc


def _exc_member_store(o, name, v, family: int) -> int:
    """Set member ``name`` of builtin exception ``o`` of ``family``
    (py_exc_member_family) to ``v``; NULL ``v`` unsets it, as deleting a
    CPython member does (it reads as None again; one that comes from the
    arguments, a msg or a SyntaxError's, stays None)."""
    if family == 8 or family == 53:
        # StopIteration and SystemExit have this one member.
        if ptr_is_null(v) != 0:
            v = global_load_ptr("py_None")
        pcc_gc_store_ptr(o, ptr_add(o, 72), v)
        return 0
    members = py_exc_members(o, 1)
    if ptr_is_null(members) != 0:
        return -1
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        py_decref(members)
        return -1
    if ptr_is_null(v) == 0:
        py_dict_set(members, key, v)
    elif family == 49 or _cstr_is_msg(name) != 0:
        py_dict_set(members, key, global_load_ptr("py_None"))
    else:
        # A member that is not set is no error to unset.
        py_dict_del(members, key)
    py_decref(key)
    py_decref(members)
    return -1 if py_err_occurred() != 0 else 0


def _sys_stream_store(o, name, v) -> int:
    """Assign (delete for a null ``v``) a stream of the sys module object:
    0, -1 with an exception, or 1 when ``name`` is not one of its streams."""
    if load_i8(name, 0) != 115 or load_i8(name, 1) != 116 or load_i8(name, 2) != 100:  # "std"
        return 1
    stream: int = py_module_object_stream(o, name)
    if stream < 0:
        return 1
    py_sys_stream_set(stream, v)
    if py_err_occurred() != 0:
        return -1
    return 0


def _instance_store(o, name, v) -> int:
    """object.__setattr__ on instance ``o``."""
    stored: int = _sys_stream_store(o, name, v)
    if stored <= 0:
        return stored
    refused: int = _builtin_instance_setattr_error(
        o, pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)), name,
    )
    if refused <= 0:
        return refused
    pcc_class_attr_res_note_store(load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), name)
    rc: int = py_instance_setattr(o, name, v)
    if rc == 0:
        return rc
    return _instance_store_status(o, name)


def _instance_remove(o, name) -> int:
    """object.__delattr__ on instance ``o``."""
    removed: int = _sys_stream_store(o, name, null())
    if removed <= 0:
        return removed
    refused: int = _builtin_instance_setattr_error(
        o, pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)), name,
    )
    if refused <= 0:
        return refused
    if py_instance_delattr(o, name) == 0:
        return 0
    return _instance_store_status(o, name)


def _extension_store(o, name, v) -> int:
    """object.__setattr__ (``v`` NULL: __delattr__) on an instance of a C type."""
    name_obj = py_str_new(name, strlen(name))
    if ptr_is_null(name_obj) != 0:
        return -1
    status: int = PyObject_GenericSetAttr(o, name_obj, v)
    py_decref(name_obj)
    return status


@c_abi_export("py_obj_generic_setattr")
def py_obj_generic_setattr(o, name, v) -> int:
    """``object.__setattr__(o, name, v)``: no ``__setattr__`` of ``o``'s
    class is asked. Only instances can have one; every other object stores
    as ``setattr`` does, except a class, which object refuses."""
    if ptr_is_null(o) == 0 and ptr_is_null(name) == 0 and is_tagged_int(o) == 0:
        tag: int = load_i32(o, 8)
        if pcc_capi_is_cext_type_tag(tag) != 0:
            return _extension_store(o, name, v)
        if _is_instance_tag(tag) != 0:
            return _instance_store(o, name, v)
        if tag == PY_TYPE_CLASS:
            return py_type_refuse_object_store(o, cstr("__setattr__"))
    return py_obj_setattr(o, name, v)


@c_abi_export("py_obj_generic_delattr")
def py_obj_generic_delattr(o, name) -> int:
    """``object.__delattr__(o, name)`` under py_obj_generic_setattr's rules."""
    if ptr_is_null(o) == 0 and ptr_is_null(name) == 0 and is_tagged_int(o) == 0:
        tag: int = load_i32(o, 8)
        if pcc_capi_is_cext_type_tag(tag) != 0:
            return _extension_store(o, name, null())
        if _is_instance_tag(tag) != 0:
            return _instance_remove(o, name)
        if tag == PY_TYPE_CLASS:
            return py_type_refuse_object_store(o, cstr("__delattr__"))
    return py_obj_delattr(o, name)


@c_abi_export("py_obj_setattr")
def py_obj_setattr(o, name, v) -> int:
    return pcc_obj_setattr_by_record(o, name, v, null())


@c_abi_export("pcc_obj_setattr_by_record")
def pcc_obj_setattr_by_record(o, name, v, site) -> int:
    """`o.name = v` for py_obj_setattr_at (py_class.py), or for no site."""
    if pcc_class_attr_store_alone(o, name, v, site) != 0:
        return 0
    if ptr_is_null(o) != 0:
        return _raise_attribute_status(o, name)
    if ptr_is_null(name) != 0:
        return _raise_attribute_status(o, name)
    if is_tagged_int(o) != 0:
        return _builtin_attribute_store_error(o, name)
    tag: int = load_i32(o, 8)
    pcc_diagnostics_runtime_log_event_code(7, 6, tag, 0, o)

    if tag == PY_TYPE_EXC:
        os_field: int = _os_error_attribute_index(name)
        if os_field >= 0 and _is_os_error(o) != 0:
            return py_os_error_set_field(o, os_field, v)

    if tag == PY_TYPE_EXC and (load_i32(o, 12) & PY_FLAG_EXC_UNICODE_PAYLOAD) != 0:
        field: int = _unicode_error_attribute_index(name)
        if field >= 0:
            return py_unicode_error_set_field(o, field, v)

    if tag == PY_TYPE_EXC:
        state_rc: int = py_exc_state_setattr(o, name, v)
        if state_rc != -2:
            return state_rc
        return _exc_dict_setattr(o, name, v)

    if pcc_capi_is_cext_type_tag(tag) != 0:
        rc: int = pcc_capi_cext_object_setattr(o, name, v)
        if rc == 0:
            return rc
        if py_err_occurred() != 0:
            return rc
        return _raise_attribute_status(o, name)
    if tag == PY_TYPE_NONE and pcc_capi_is_type_object_value(o) != 0:
        # A C extension type: setattr(cls, name, value) writes its class
        # dict, through its metatype's tp_setattro.
        rc: int = pcc_capi_type_object_setattr(o, name, v)
        if rc == 0:
            return rc
        if py_err_occurred() != 0:
            return rc
        return _raise_attribute_status(o, name)
    if _is_instance_tag(tag) != 0:
        hooked: int = py_obj_run_store_hook(o, name, v, 0)
        if hooked <= 0:
            return hooked
        return _instance_store(o, name, v)
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        hooked: int = py_obj_run_store_hook(o, name, v, 0)
        if hooked <= 0:
            return hooked
        rc: int = py_class_setattr(o, name, v)
        if rc == 0:
            return rc
        if py_err_occurred() != 0:
            return rc
    if tag == PY_TYPE_FUNC:  # PY_TYPE_FUNC
        if _cstr_is_dunder_dict(name) != 0:
            if _type_of(v) != PY_TYPE_DICT:
                py_raise_owned(py_exc_new(3, cstr("function __dict__ must be set to a dictionary")))
                return -1
        if py_annotations_name(name) != 0:
            return py_annotations_store(_func_member_dict(o, 1), name, v, 1)
        if _cstr_is_dunder_code(name) != 0:
            return py_func_set_code(o, v)
        if load_i8(name, 0) != 95 and _func_type_tag(o) == -4:
            return _no_dict_setattr_error(o, cstr("builtin_function_or_method"), name)
        if _type_of(v) != PY_TYPE_STR and _func_name_must_be_str(o, name, v) != 0:
            return -1
        # The attribute dictionary is itself one entry of the member dict.
        if _cstr_is_dunder_dict(name) != 0 or _func_own_member(name) != 0:
            attrs = _func_member_dict(o, 1)
        else:
            attrs = _func_attribute_dict(o, 1)
        if ptr_is_null(attrs) != 0:
            return _raise_attribute_status(o, name)
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return _raise_attribute_status(o, name)
        py_dict_set(attrs, key, v)
        py_decref(key)
        return 0
    if tag == PY_TYPE_CLASS:
        return _raise_attribute_status(o, name)
    if tag == PY_TYPE_PROPERTY:
        return _property_store(o, name, v)
    if tag == PY_TYPE_FILE:
        return _file_store(o, name, v)
    return _builtin_attribute_store_error(o, name)


def _file_store(o, name, v) -> int:
    """Store ``name`` on file ``o`` (NULL ``v``: delete it)."""
    status: int = py_file_store(o, name, v)
    if status == 1:
        return _raise_attribute_status(o, name)
    if status == 2:
        return _builtin_attribute_store_error(o, name)
    return status


def _property_store(o, name, v) -> int:
    """Store ``name`` on property ``o`` (NULL ``v``: delete it). ``__doc__``
    is its one writable member; the accessors are read-only ones."""
    if strcmp(name, cstr("__doc__")) == 0:
        py_property_set_doc(o, v)
        return 0
    if _names_contain(cstr(" fget fset fdel "), name) != 0:
        py_raise_owned(py_exc_new(6, cstr("readonly attribute")))
        return -1
    return _builtin_attribute_store_error(o, name)


@c_abi_export("py_obj_delattr")
def py_obj_delattr(o, name) -> int:
    if ptr_is_null(o) != 0:
        return -1
    if ptr_is_null(name) != 0:
        return -1
    if is_tagged_int(o) != 0:
        return _builtin_attribute_store_error(o, name)
    tag: int = load_i32(o, 8)
    pcc_diagnostics_runtime_log_event_code(7, 7, tag, 0, o)

    if tag == PY_TYPE_EXC:
        state_rc: int = py_exc_state_setattr(o, name, null())
        if state_rc != -2:
            return state_rc
        os_field: int = _os_error_attribute_index(name)
        if os_field > 0 and _is_os_error(o) != 0:
            return py_os_error_set_field(o, os_field, null())
        return _exc_dict_delattr(o, name)

    # A NULL value deletes in tp_setattro.
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return pcc_capi_cext_object_setattr(o, name, null())
    if tag == PY_TYPE_NONE and pcc_capi_is_type_object_value(o) != 0:
        return pcc_capi_type_object_setattr(o, name, null())
    if _is_instance_tag(tag) != 0:
        hooked: int = py_obj_run_store_hook(o, name, null(), 1)
        if hooked <= 0:
            return hooked
        return _instance_remove(o, name)
    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        hooked: int = py_obj_run_store_hook(o, name, null(), 1)
        if hooked <= 0:
            return hooked
        return _delattr_status(o, name, py_class_delattr(o, name))
    if tag == PY_TYPE_FUNC:
        return _func_delattr(o, name)
    if tag == PY_TYPE_PROPERTY:
        return _property_store(o, name, null())
    if tag == PY_TYPE_FILE:
        return _file_store(o, name, null())
    return _builtin_attribute_store_error(o, name)


def _func_name_must_be_str(o, name, v) -> int:
    """1 with CPython's TypeError when ``name`` is a name of function ``o``
    and ``v``, NULL for a delete, is not a str; else 0."""
    if _cstr_is_dunder_name(name) == 0 and _cstr_is_dunder_qualname(name) == 0:
        return 0
    if ptr_is_null(v) == 0 and is_tagged_int(v) == 0 and ptr_is_null(py_str_payload(v)) == 0:
        return 0
    if _func_type_tag(o) != PY_TYPE_FUNC:
        return 0
    if _cstr_is_dunder_name(name) != 0:
        py_raise_owned(py_exc_new(3, cstr("__name__ must be set to a string object")))
    else:
        py_raise_owned(py_exc_new(3, cstr("__qualname__ must be set to a string object")))
    return 1


def _func_delattr(o, name) -> int:
    """Delete ``name`` from the dict of function ``o`` where
    py_obj_setattr keeps it: CPython's AttributeError when it is not
    there, and its TypeError for a name and ``__dict__`` itself. A function
    without ``__module__`` or ``__doc__`` has None for it."""
    if _cstr_is_dunder_dict(name) != 0:
        py_raise_owned(py_exc_new(3, cstr("cannot delete __dict__")))
        return -1
    if _func_name_must_be_str(o, name, null()) != 0:
        return -1
    if _func_type_tag(o) == PY_TYPE_FUNC and (strcmp(name, cstr("__module__")) == 0 or _cstr_is_dunder_doc(name) != 0):
        return py_obj_setattr(o, name, global_load_ptr("py_None"))
    if py_annotations_name(name) != 0:
        return py_annotations_store(_func_member_dict(o, 1), name, null(), 1)
    if _func_own_member(name) != 0:
        attrs = _func_member_dict(o, 0)
    else:
        attrs = _func_attribute_dict(o, 0)
    rc: int = -1
    if ptr_is_null(attrs) == 0:
        key = py_str_new(name, strlen(name))
        if ptr_is_null(key) != 0:
            return -1
        rc = py_dict_del(attrs, key)
        py_decref(key)
    if rc != 0 and py_err_occurred() == 0:
        return _raise_attribute_status(o, name)
    return 0 if rc == 0 else -1


def _delattr_status(o, name, rc: int) -> int:
    """``rc`` of a delete that may fail without setting an exception (an
    attribute or unset slot that is not there): CPython's AttributeError
    then, so no caller sees a bare failure."""
    if rc != 0 and py_err_occurred() == 0:
        return _raise_attribute_status(o, name)
    return rc


def _require_call_result(result, callee, message):
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        py_runtime_error_if_unset(callee, message)
    return result


def _raise_not_callable(callable, tag: int):
    pcc_diagnostics_runtime_log_event_code(7, 10, tag, 0, callable)
    return py_raise_named_error(3, cstr("'"), callable, cstr("' object is not callable"))


@c_abi_export("pcc_constructed_class")
def _constructed_class(obj, cls):
    """BORROWED class of ``obj``, made by ``cls.__new__``, when that is ``cls``
    or a class derived from it; else NULL. Its ``__init__`` runs on ``obj``."""
    if ptr_is_null(obj) != 0 or ptr_is_null(cls) != 0:
        return null()
    if is_tagged_int(obj) != 0:
        return null()
    owner = null()
    if load_i32(obj, 8) == PY_TYPE_CLASS:
        # A metaclass's __new__ made a class: it is an instance of its
        # metaclass, so the metaclass's __init__ runs on it.
        owner = py_class_metaclass(obj)
        if ptr_is_null(owner) != 0:
            return null()
        py_decref(owner)  # the class keeps it
    elif _is_instance_tag(load_i32(obj, 8)) != 0:
        owner = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    else:
        return null()
    if ptr_eq(owner, cls) != 0 or _obj_issubclass(owner, cls, 0) != 0:
        return owner
    return null()


def _builtin_exception_class_tag(cls) -> int:
    """Index of ``cls`` in the builtin exception class table, or -1.

    Reads the cache directly so the probe never materializes a class.
    """
    tag: int = 0
    while tag < 65:  # PY_EXC_N_BUILTIN
        if ptr_eq(load_ptr(global_addr("py_exc_classes"), tag * 8), cls) != 0:
            return tag
        tag = tag + 1
    return -1


define_global_i32("pcc_exception_call_owned_map", 1)


def _exc_check_keywords(family: int, type_name, kwargs) -> int:
    """Check keyword arguments ``kwargs`` (a dict, None or NULL) of the
    __init__ of member family ``family`` (py_exc_member_family): only
    ImportError's, AttributeError's and NameError's take any, members. 0,
    or -1 with CPython's TypeError: a keyword that is not a str, no keyword
    taken (named after ``type_name``, the instance's type) or one that is
    not a member (named after the family)."""
    if ptr_is_null(kwargs) != 0 or _type_of(kwargs) != PY_TYPE_DICT or py_dict_len(kwargs) == 0:
        return 0
    keys = py_dict_keys(kwargs)
    if ptr_is_null(keys) != 0:
        return -1
    count: int = py_list_len(keys)
    rc: int = 0
    index: int = 0
    while index < count and rc == 0:
        key = py_list_get(keys, index)
        if ptr_is_null(key) != 0:
            rc = -1
        elif py_str_check(key) == 0:
            py_raise_owned(py_exc_new(3, cstr("keywords must be strings")))
            rc = -1
        py_decref(key)
        index = index + 1
    index = 0
    while index < count and rc == 0:
        key = py_list_get(keys, index)
        message = stack_alloc(192)
        end: int = 0
        if family != 20 and family != 6 and family != 10:
            if strlen(type_name) < 128:
                end = _cstr_append(message, 0, type_name)
            end = _cstr_append(message, end, cstr("() takes no keyword arguments"))
            rc = -1
        elif _exc_keyword_member(family, py_str_utf8(py_str_payload(key))) == 0:
            if family == 20:
                end = _cstr_append(message, 0, cstr("ImportError"))
            elif family == 6:
                end = _cstr_append(message, 0, cstr("AttributeError"))
            else:
                end = _cstr_append(message, 0, cstr("NameError"))
            end = _cstr_append(message, end, cstr("() got an unexpected keyword argument '"))
            if strlen(py_str_utf8(py_str_payload(key))) < 64:
                end = _cstr_append(message, end, py_str_utf8(py_str_payload(key)))
            end = _cstr_append(message, end, cstr("'"))
            rc = -1
        py_decref(key)
        if rc != 0:
            store_i8(message, end, 0)
            py_raise_owned(py_exc_new(3, message))
        index = index + 1
    py_decref(keys)
    return rc


def _exc_set_keywords(target, kwargs) -> int:
    """Set each checked keyword member in ``kwargs`` on exception ``target``."""
    if ptr_is_null(kwargs) != 0 or _type_of(kwargs) != PY_TYPE_DICT or py_dict_len(kwargs) == 0:
        return 0
    keys = py_dict_keys(kwargs)
    if ptr_is_null(keys) != 0:
        return -1
    count: int = py_list_len(keys)
    rc: int = 0
    index: int = 0
    while index < count and rc == 0:
        key = py_list_get(keys, index)
        value = py_dict_get(kwargs, key)
        rc = -1
        if ptr_is_null(value) == 0:
            rc = py_obj_setattr(target, py_str_utf8(py_str_payload(key)), value)
            py_decref(value)
        py_decref(key)
        index = index + 1
    py_decref(keys)
    return rc


def _builtin_exception_call_keywords(cls, args, nargs: int, kwargs):
    """``category(*args, **kwargs)`` for a builtin exception class. The
    keywords are checked first: OSError's remapping cannot rename the
    error."""
    if _exc_check_keywords(py_exc_member_family(cls), load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), kwargs) != 0:
        return null()
    owned = stack_alloc(C_POINTER_SIZE)
    store_ptr(owned, 0, _builtin_exception_call(cls, args, nargs))
    pcc_gc_frame_enter(global_addr("pcc_exception_call_owned_map"), owned)
    if ptr_is_null(load_ptr(owned, 0)) == 0 and _exc_set_keywords(load_ptr(owned, 0), kwargs) != 0:
        pcc_gc_store_root(owned, null())
    pcc_gc_frame_leave(owned)
    return pcc_gc_take_slot(owned)


def _builtin_exception_call(cls, args, nargs: int):
    """``category(message)`` for a builtin exception class value.

    Structured builtin payloads use dedicated constructors. Remaining classes
    retain the message-only path used by static ``ValueError("x")`` calls;
    generic class allocation would lose their message and ``args``.
    """
    exception_tag: int = _builtin_exception_class_tag(cls)
    if exception_tag == 14 or (exception_tag >= 34 and exception_tag <= 48):
        # The contiguous FileNotFoundError..ConnectionResetError family.
        # Only OSError itself remaps errno; explicit subclasses keep tag.
        return py_os_error_new(exception_tag, args)
    if exception_tag == 58:
        return py_unicode_decode_error_new(args)
    if exception_tag == 59:
        return py_unicode_encode_error_new(args)
    if nargs == 0:
        return py_exc_new_with_class(cls, null())
    e = py_exc_new_with_class(cls, null())
    if ptr_is_null(e) != 0:
        return null()
    if nargs > 1:
        # Two or more arguments keep the whole tuple. The new exception is
        # rooted across the store, which takes the graph lock.
        owned = stack_alloc(C_POINTER_SIZE)
        store_ptr(owned, 0, e)
        pcc_gc_frame_enter(global_addr("pcc_exception_call_owned_map"), owned)
        if py_exc_set_args(load_ptr(owned, 0), args) != 0:
            pcc_gc_store_root(owned, null())
        pcc_gc_frame_leave(owned)
        return pcc_gc_take_slot(owned)
    value = py_tuple_get(args, 0)
    pcc_gc_store_ptr(e, ptr_add(e, 24), value)
    py_decref(value)
    return e


_DESCRIPTOR_ARGS = 0
_DESCRIPTOR_KWARGS = 1
_DESCRIPTOR_FGET = 2
_DESCRIPTOR_FSET = 3
_DESCRIPTOR_FDEL = 4
_DESCRIPTOR_DOC = 5
_DESCRIPTOR_RESULT = 6
_DESCRIPTOR_KEY = 7
_DESCRIPTOR_ERROR = 8
_DESCRIPTOR_SLOT_COUNT = 9
_DESCRIPTOR_INPUT_COUNT = 2
# property(fget, fset, fdel, doc): the FGET..DOC slots.
_PROPERTY_PARAMETER_COUNT = 4

define_global_i32("pcc_descriptor_call_borrowed_map", -2)
define_global_i32("pcc_descriptor_call_owned_map", 9)


def _descriptor_call_adopt(slots, tokens, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = pcc_gc_foreign_lease_acquire(slot)
    store_i64(tokens, index * C_POINTER_SIZE, token)
    if token < 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(7, cstr("descriptor constructor owner lease failed")))
        return -1
    return -1 if py_err_occurred() != 0 else 0


def _descriptor_call_clear(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = load_i64(tokens, index * C_POINTER_SIZE)
    if token >= 0:
        if pcc_gc_foreign_lease_release(slot, token) != 0:
            pcc_platform_abort()
            return
    store_i64(tokens, index * C_POINTER_SIZE, -1)
    pcc_gc_store_root(slot, null())


# Builtin value constructors share the descriptor frame: CPython's argument
# clinic unpacks int/str/bytes/bytearray/complex/dict arguments into its
# three parameter slots, each holding its own counted lease, so a callback
# such as __index__ or __complex__ cannot move an operand under the
# constructor. The parameters are the FGET/FSET/FDEL slots; a literal,
# since a port module constant initialised from another name reads zero.
_CONSTRUCTOR_PARAMETER = 2
_CONSTRUCTOR_PARAMETER_COUNT = 3


def _constructor_tag(tag: int) -> int:
    if tag == PY_TYPE_INT or tag == PY_TYPE_STR or tag == PY_TYPE_DICT:
        return 1
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_COMPLEX:
        return 1
    return 1 if tag == PY_TYPE_MEMORYVIEW else 0


def _constructor_owner(tag: int):
    if tag == PY_TYPE_INT:
        return cstr("int")
    if tag == PY_TYPE_STR:
        return cstr("str")
    if tag == PY_TYPE_BYTES:
        return cstr("bytes")
    if tag == PY_TYPE_BYTEARRAY:
        return cstr("bytearray")
    if tag == PY_TYPE_COMPLEX:
        return cstr("complex")
    if tag == PY_TYPE_MEMORYVIEW:
        return cstr("memoryview")
    return cstr("dict")


def _constructor_maximum(tag: int) -> int:
    if tag == PY_TYPE_INT or tag == PY_TYPE_COMPLEX:
        return 2
    if tag == PY_TYPE_DICT or tag == PY_TYPE_MEMORYVIEW:
        return 1
    return _CONSTRUCTOR_PARAMETER_COUNT


def _constructor_parameter_name(tag: int, index: int):
    """The keyword of a constructor's ``index``-th parameter; NULL when it
    is positional-only (int's x, dict's source) or past the signature."""
    if tag == PY_TYPE_INT:
        if index == 1:
            return cstr("base")
        return null()
    if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        if index == 0:
            if tag == PY_TYPE_STR:
                return cstr("object")
            return cstr("source")
        if index == 1:
            return cstr("encoding")
        if index == 2:
            return cstr("errors")
        return null()
    if tag == PY_TYPE_COMPLEX:
        if index == 0:
            return cstr("real")
        if index == 1:
            return cstr("imag")
    if tag == PY_TYPE_MEMORYVIEW and index == 0:
        return cstr("object")
    if tag == PY_TYPE_PROPERTY:
        if index == 0:
            return cstr("fget")
        if index == 1:
            return cstr("fset")
        if index == 2:
            return cstr("fdel")
        if index == 3:
            return cstr("doc")
    return null()


def _constructor_append_type_name(message, at: int, value) -> int:
    name = _obj_type_name_cstr(value)
    index: int = 0
    while index < 100 and load_i8(name, index) != 0:
        store_i8(message, at, load_i8(name, index))
        at = at + 1
        index = index + 1
    return at


def _constructor_clinic_arity_error(owner, maximum: int, nargs: int, given: int) -> int:
    """Argument clinic's "bytes() takes at most 3 arguments (4 given)"; a
    call without positional arguments counts keyword arguments."""
    message = stack_alloc(120)
    at: int = _cstr_append(message, 0, owner)
    at = _cstr_append(message, at, cstr("() takes at most "))
    at = _bound_method_decimal(message, at, maximum)
    if nargs == 0:
        at = _cstr_append(message, at, cstr(" keyword"))
    at = _cstr_append(message, at, cstr(" argument (") if maximum == 1 else cstr(" arguments ("))
    at = _bound_method_decimal(message, at, given)
    at = _cstr_append(message, at, cstr(" given)"))
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))
    return -1


def _constructor_keyword_lookup(slots, tokens, name):
    """A NEW reference to the call's keyword argument ``name``, or NULL --
    with the exception set when the lookup itself failed."""
    store_ptr(slots, _DESCRIPTOR_KEY * C_POINTER_SIZE, py_str_new(name, strlen(name)))
    if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_KEY) != 0:
        return null()
    key = load_ptr(slots, _DESCRIPTOR_KEY * C_POINTER_SIZE)
    if ptr_is_null(key) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("constructor keyword allocation failed")))
        return null()
    value = py_dict_get(load_ptr(slots, _DESCRIPTOR_KWARGS * C_POINTER_SIZE), key)
    _descriptor_call_clear(slots, tokens, _DESCRIPTOR_KEY)
    return value


def _constructor_accepts_keyword(tag: int, maximum: int, text) -> int:
    index: int = 0
    while index < maximum:
        name = _constructor_parameter_name(tag, index)
        if ptr_is_null(name) == 0 and strcmp(name, text) == 0:
            return 1
        index = index + 1
    return 0


def _constructor_keyword_error(slots, tokens, tag: int, owner, nargs: int, maximum: int) -> int:
    """The TypeError for keywords left after unpacking: a parameter given by
    name and by position, else the first keyword outside the signature."""
    message = stack_alloc(240)
    at: int = 0
    length: int = 0
    offset: int = 0
    index: int = 0
    while index < nargs:
        name = _constructor_parameter_name(tag, index)
        if ptr_is_null(name) == 0:
            value = _constructor_keyword_lookup(slots, tokens, name)
            if ptr_is_null(value) == 0:
                py_decref(value)
                at = _cstr_append(message, 0, cstr("argument for "))
                at = _cstr_append(message, at, owner)
                at = _cstr_append(message, at, cstr("() given by name ('"))
                at = _cstr_append(message, at, name)
                at = _cstr_append(message, at, cstr("') and position ("))
                at = _bound_method_decimal(message, at, index + 1)
                at = _cstr_append(message, at, cstr(")"))
                store_i8(message, at, 0)
                py_raise_owned(py_exc_new(3, message))
                return -1
            if py_err_occurred() != 0:
                return -1
        index = index + 1
    # The key list stays in the result slot, which the frame releases on
    # this failure path.
    store_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE,
              py_dict_keys(load_ptr(slots, _DESCRIPTOR_KWARGS * C_POINTER_SIZE)))
    if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_RESULT) != 0:
        return -1
    count: int = 0
    if ptr_is_null(load_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE)) == 0:
        count = py_list_len(load_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE))
    status: int = 0
    index = 0
    while index < count and status == 0:
        key = py_list_get(load_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE), index)
        if ptr_is_null(key) == 0:
            # The message is copied out before the key is released, and the
            # key before the exception allocates.
            if py_str_check(key) == 0:
                py_decref(key)
                py_raise_owned(py_exc_new(3, cstr("keywords must be strings")))
                status = -1
            elif _constructor_accepts_keyword(tag, maximum, py_str_utf8(py_str_payload(key))) == 0:
                text = py_str_utf8(py_str_payload(key))
                at = _cstr_append(message, 0, owner)
                at = _cstr_append(message, at, cstr("() got an unexpected keyword argument '"))
                length = strlen(text)
                if length > 100:
                    length = 100
                offset = 0
                while offset < length:
                    store_i8(message, at, load_i8(text, offset))
                    at = at + 1
                    offset = offset + 1
                at = _cstr_append(message, at, cstr("'"))
                store_i8(message, at, 0)
                py_decref(key)
                py_raise_owned(py_exc_new(3, message))
                status = -1
            else:
                py_decref(key)
        index = index + 1
    if status == 0:
        py_runtime_error_if_unset(
            cstr("builtin constructor"), cstr("builtin constructor left keyword arguments unmatched"),
        )
    return -1


def _constructor_text_argument(slots, tag: int, owner, index: int) -> int:
    """str/bytes take encoding and errors as str: 0, or -1 with CPython's
    "bytes() argument 'encoding' must be str, not int"."""
    value = load_ptr(slots, (_CONSTRUCTOR_PARAMETER + index) * C_POINTER_SIZE)
    if ptr_is_null(value) != 0 or _type_of(value) == PY_TYPE_STR:
        return 0
    message = stack_alloc(200)
    at: int = _cstr_append(message, 0, owner)
    at = _cstr_append(message, at, cstr("() argument '"))
    at = _cstr_append(message, at, _constructor_parameter_name(tag, index))
    at = _cstr_append(message, at, cstr("' must be str, not "))
    store_i8(message, at, 0)
    py_raise_argument_error(message, value)
    return -1


def _constructor_publish(slots, tokens, result) -> int:
    store_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE, result)
    if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_RESULT) != 0:
        return -1
    if ptr_is_null(result) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("builtin constructor returned NULL without an exception")))
        return -1
    return 0


def _constructor_bytes(slots, tokens, tag: int, owner) -> int:
    """bytes_new / bytearray___init__: encode a str source, else convert."""
    if _constructor_text_argument(slots, tag, owner, 1) != 0:
        return -1
    if _constructor_text_argument(slots, tag, owner, 2) != 0:
        return -1
    source = load_ptr(slots, _CONSTRUCTOR_PARAMETER * C_POINTER_SIZE)
    encoding = load_ptr(slots, (_CONSTRUCTOR_PARAMETER + 1) * C_POINTER_SIZE)
    errors = load_ptr(slots, (_CONSTRUCTOR_PARAMETER + 2) * C_POINTER_SIZE)
    text = py_str_payload(source)
    if ptr_is_null(text) == 0:
        # The slot keeps the instance, and with it its text, alive.
        source = text
        if ptr_is_null(encoding) != 0:
            py_raise_owned(py_exc_new(3, cstr("string argument without an encoding")))
            return -1
        if tag == PY_TYPE_BYTES:
            return _constructor_publish(slots, tokens, py_str_encode_with_encoding(source, encoding, errors))
        # The encoded bytes stay in the scratch slot until the bytearray copy
        # is published.
        store_ptr(slots, _DESCRIPTOR_KEY * C_POINTER_SIZE,
                  py_str_encode_with_encoding(source, encoding, errors))
        if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_KEY) != 0:
            return -1
        encoded = load_ptr(slots, _DESCRIPTOR_KEY * C_POINTER_SIZE)
        if ptr_is_null(encoded) != 0:
            return _constructor_publish(slots, tokens, null())
        if _constructor_publish(slots, tokens, py_bytearray_from_obj(encoded)) != 0:
            return -1
        _descriptor_call_clear(slots, tokens, _DESCRIPTOR_KEY)
        return 0
    if ptr_is_null(encoding) == 0:
        py_raise_owned(py_exc_new(3, cstr("encoding without a string argument")))
        return -1
    if ptr_is_null(errors) == 0:
        py_raise_owned(py_exc_new(3, cstr("errors without a string argument")))
        return -1
    if tag == PY_TYPE_BYTEARRAY:
        return _constructor_publish(slots, tokens, py_bytearray_from_obj(source))
    if ptr_is_null(source) != 0:
        return _constructor_publish(slots, tokens, py_bytes_new(null(), 0))
    return _constructor_publish(slots, tokens, py_bytes_from_obj(source))


def _constructor_dict(slots, tokens, nkwargs: int) -> int:
    """dict(source, **kwargs): the update protocol, then the keywords."""
    if _constructor_publish(slots, tokens, py_dict_new()) != 0:
        return -1
    source = load_ptr(slots, _CONSTRUCTOR_PARAMETER * C_POINTER_SIZE)
    if ptr_is_null(source) == 0:
        py_dict_update(load_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE), source)
        if py_err_occurred() != 0:
            return -1
    if nkwargs != 0:
        py_dict_update(load_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE),
                       load_ptr(slots, _DESCRIPTOR_KWARGS * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
    return 0


def _constructor_result(slots, tokens, tag: int, owner) -> int:
    first = load_ptr(slots, _CONSTRUCTOR_PARAMETER * C_POINTER_SIZE)
    second = load_ptr(slots, (_CONSTRUCTOR_PARAMETER + 1) * C_POINTER_SIZE)
    if tag == PY_TYPE_INT:
        if ptr_is_null(first) != 0:
            if ptr_is_null(second) == 0:
                py_raise_owned(py_exc_new(3, cstr("int() missing string argument")))
                return -1
            return _constructor_publish(slots, tokens, py_int_from_i64(0))
        if ptr_is_null(second) != 0:
            # One owner for int(x): exact floats, __int__/__index__ and
            # CPython's TypeError.
            return _constructor_publish(slots, tokens, py_obj_as_int_object(first, 10))
        return _constructor_publish(slots, tokens, py_obj_as_int_object_args(first, second))
    if tag == PY_TYPE_STR:
        if _constructor_text_argument(slots, tag, owner, 1) != 0:
            return -1
        if _constructor_text_argument(slots, tag, owner, 2) != 0:
            return -1
        third = load_ptr(slots, (_CONSTRUCTOR_PARAMETER + 2) * C_POINTER_SIZE)
        if ptr_is_null(first) != 0:
            return _constructor_publish(slots, tokens, py_str_new(cstr(""), 0))
        if ptr_is_null(second) != 0 and ptr_is_null(third) != 0:
            return _constructor_publish(slots, tokens, py_obj_str(first))
        return _constructor_publish(slots, tokens, py_bytes_decode_with_encoding(first, second, third))
    if tag == PY_TYPE_COMPLEX:
        return _constructor_publish(slots, tokens, py_complex_from_parts(first, second))
    if tag == PY_TYPE_MEMORYVIEW:
        if ptr_is_null(first) != 0:
            py_raise_owned(py_exc_new(3, cstr("memoryview() missing required argument 'object' (pos 1)")))
            return -1
        return _constructor_publish(slots, tokens, py_memoryview_new(first))
    return _constructor_bytes(slots, tokens, tag, owner)


def _constructor_call_body(slots, tokens, tag: int) -> int:
    """Construct a builtin value from this frame's leased call arguments:
    CPython's vectorcall arity check, then the argument clinic's unpacking
    (positions, then keywords, then any keyword left over)."""
    args = load_ptr(slots, _DESCRIPTOR_ARGS * C_POINTER_SIZE)
    nargs: int = 0
    if ptr_is_null(args) == 0:
        nargs = py_tuple_len(args)
    kwargs = load_ptr(slots, _DESCRIPTOR_KWARGS * C_POINTER_SIZE)
    nkwargs: int = 0
    if ptr_is_null(kwargs) == 0 and _type_of(kwargs) == PY_TYPE_DICT:
        nkwargs = py_dict_len(kwargs)
    owner = _constructor_owner(tag)
    maximum: int = _constructor_maximum(tag)
    if tag == PY_TYPE_DICT:
        if nargs > maximum:
            _builtin_arity_error(owner, maximum, nargs)
            return -1
    elif (tag == PY_TYPE_INT or tag == PY_TYPE_STR) and nkwargs == 0 and nargs > maximum:
        _builtin_arity_error(owner, maximum, nargs)
        return -1
    elif nargs + nkwargs > maximum:
        return _constructor_clinic_arity_error(owner, maximum, nargs, nargs + nkwargs)
    index: int = 0
    while index < nargs:
        store_ptr(slots, (_CONSTRUCTOR_PARAMETER + index) * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _DESCRIPTOR_ARGS * C_POINTER_SIZE), index))
        if _descriptor_call_adopt(slots, tokens, _CONSTRUCTOR_PARAMETER + index) != 0:
            return -1
        index = index + 1
    if tag == PY_TYPE_DICT:
        return _constructor_dict(slots, tokens, nkwargs)
    remaining: int = nkwargs
    while index < maximum and remaining > 0:
        name = _constructor_parameter_name(tag, index)
        if ptr_is_null(name) == 0:
            value = _constructor_keyword_lookup(slots, tokens, name)
            if ptr_is_null(value) == 0:
                store_ptr(slots, (_CONSTRUCTOR_PARAMETER + index) * C_POINTER_SIZE, value)
                if _descriptor_call_adopt(slots, tokens, _CONSTRUCTOR_PARAMETER + index) != 0:
                    return -1
                remaining = remaining - 1
            elif py_err_occurred() != 0:
                return -1
        index = index + 1
    if tag == PY_TYPE_MEMORYVIEW and index > nargs and remaining == nkwargs:
        # Its one parameter is required, which is checked before the names.
        remaining = 0
    if remaining > 0:
        return _constructor_keyword_error(slots, tokens, tag, owner, nargs, maximum)
    return _constructor_result(slots, tokens, tag, owner)


def _descriptor_call_body(slots, tokens, tag: int) -> int:
    if _constructor_tag(tag) != 0:
        return _constructor_call_body(slots, tokens, tag)
    args = load_ptr(slots, _DESCRIPTOR_ARGS * C_POINTER_SIZE)
    nargs: int = 0
    if ptr_is_null(args) == 0:
        nargs = py_tuple_len(args)
    kwargs = load_ptr(slots, _DESCRIPTOR_KWARGS * C_POINTER_SIZE)
    nkwargs: int = 0
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        nkwargs = py_dict_len(kwargs)
    if tag == PY_TYPE_FLOAT:
        if nkwargs != 0:
            py_raise_owned(py_exc_new(3, cstr("float() takes no keyword arguments")))
            return -1
        if nargs > 1:
            _builtin_arity_error(cstr("float"), 1, nargs)
            return -1
    elif tag != PY_TYPE_PROPERTY:
        if nkwargs != 0:
            py_raise_owned(py_exc_new(3, cstr("staticmethod() takes no keyword arguments")
                                      if tag == PY_TYPE_STATICMETHOD
                                      else cstr("classmethod() takes no keyword arguments")))
            return -1
        if nargs != 1:
            message = stack_alloc(80)
            at: int = _cstr_append(message, 0, cstr("staticmethod")
                                   if tag == PY_TYPE_STATICMETHOD else cstr("classmethod"))
            at = _cstr_append(message, at, cstr(" expected 1 argument, got "))
            decimal = stack_alloc(24)
            at = _cstr_append(message, at, pcc_class_member_decimal(decimal, nargs))
            store_i8(message, at, 0)
            py_raise_owned(py_exc_new(3, message))
            return -1
    elif nargs + nkwargs > _PROPERTY_PARAMETER_COUNT:
        return _constructor_clinic_arity_error(
            cstr("property"), _PROPERTY_PARAMETER_COUNT, nargs, nargs + nkwargs,
        )
    index: int = 0
    while index < nargs:
        store_ptr(slots, (_DESCRIPTOR_FGET + index) * C_POINTER_SIZE,
                  py_tuple_get(load_ptr(slots, _DESCRIPTOR_ARGS * C_POINTER_SIZE), index))
        if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_FGET + index) != 0:
            return -1
        index = index + 1
    if tag == PY_TYPE_PROPERTY and nkwargs != 0:
        matched: int = 0
        index = nargs
        while index < _PROPERTY_PARAMETER_COUNT:
            value = _constructor_keyword_lookup(slots, tokens, _constructor_parameter_name(tag, index))
            if ptr_is_null(value) == 0:
                store_ptr(slots, (_DESCRIPTOR_FGET + index) * C_POINTER_SIZE, value)
                if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_FGET + index) != 0:
                    return -1
                matched = matched + 1
            elif py_err_occurred() != 0:
                return -1
            index = index + 1
        if matched != nkwargs:
            # A parameter given by name and by position, or an unknown name.
            return _constructor_keyword_error(
                slots, tokens, tag, cstr("property"), nargs, _PROPERTY_PARAMETER_COUNT,
            )
    if tag == PY_TYPE_FLOAT:
        # Reuse this constructor's argument/result leases: a lease on args
        # alone cannot keep its element's address stable across __float__.
        number: float = 0.0
        if nargs == 1:
            number = py_float_value_of(load_ptr(slots, _DESCRIPTOR_FGET * C_POINTER_SIZE))
            if py_err_occurred() != 0:
                return -1
        store_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE,
                  py_float_from_f64(number))
    elif tag == PY_TYPE_STATICMETHOD:
        store_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE,
                  py_staticmethod_new(load_ptr(slots, _DESCRIPTOR_FGET * C_POINTER_SIZE)))
    elif tag == PY_TYPE_CLASSMETHOD:
        store_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE,
                  py_classmethod_new(load_ptr(slots, _DESCRIPTOR_FGET * C_POINTER_SIZE)))
    else:
        store_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE,
                  py_property_new_doc(load_ptr(slots, _DESCRIPTOR_FGET * C_POINTER_SIZE),
                                      load_ptr(slots, _DESCRIPTOR_FSET * C_POINTER_SIZE),
                                      load_ptr(slots, _DESCRIPTOR_FDEL * C_POINTER_SIZE),
                                      load_ptr(slots, _DESCRIPTOR_DOC * C_POINTER_SIZE)))
    if _descriptor_call_adopt(slots, tokens, _DESCRIPTOR_RESULT) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE)) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("descriptor constructor allocation failed")))
        return -1
    return 0


# Mirrors py_class_create.py: set by py_class_mark_exception_subclass.
_EXCEPTION_SUBCLASS_CLASS_FLAG = 16777216


@c_abi_export("py_exception_new_args")
def py_exception_new_args(inst, args):
    """Return the owned instance after storing ``args``, or NULL on error.

    BaseException.__new__ keeps the constructor arguments as ``args`` before
    any __init__ runs; an __init__ calling super().__init__ replaces them.
    Keywords belong to __init__, so __new__ passes none. The initializer
    copies from registered roots, so the borrowed inputs form one frame, and
    the instance is read back from that frame: the initializer can relocate
    it. On error the instance's reference is released.

    OSError.__new__ sets the fields as well, unless it leaves all of that to
    an __init__ of the program; ``args`` is empty until then.
    """
    slots = stack_alloc(_EXC_INIT_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _EXC_INIT_SLOT_COUNT * C_POINTER_SIZE)
    family: int = 0
    if py_exc_member_family(inst) == 14:
        family = 14
        if _os_error_new_did_init(inst) == 0:
            family = 0
            args = null()
    store_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE, inst)
    pcc_gc_frame_enter(global_addr("pcc_exc_init_borrowed_map"), slots)
    status: int = 0
    if ptr_is_null(args) != 0:
        store_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE, py_tuple_new(0))
        if ptr_is_null(load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE)) != 0:
            status = -1
    else:
        py_incref(args)
        store_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE, args)
    if status == 0:
        status = _exc_init_slots(slots, family)
    return _exception_init_finish(slots, status)


def _exception_init_finish(slots, status: int):
    """Close the frame of ``slots``, whose args are owned: the instance, or
    NULL with its reference released when ``status`` is an error."""
    owned_args = load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE)
    if ptr_is_null(owned_args) == 0:
        py_decref(owned_args)
    result = load_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    if status != 0:
        py_decref(result)
        _require_call_result(null(), cstr("exception initializer"),
                             cstr("exception initializer failed without an exception"))
        return null()
    return result


def _exception_base_init(inst, cls, args, kwargs):
    """The builtin exception's __init__ for a new ``inst`` of a program's class
    ``cls`` that comes to no other first. Returns the instance, which this can
    move, or NULL with its reference released."""
    family: int = py_exc_member_family(cls)
    own_new: int = 0
    if family == 0 or family == 14:
        own_new = py_class_exception_override(cls, cstr("__new__"))
        if family == 14 and own_new != 0:
            # OSError's __init__ leaves all to its __new__, which the
            # program's __new__ has called.
            return inst
    if _exc_check_keywords(family, load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET), kwargs) != 0:
        py_decref(inst)
        return null()
    if family == 14 or family == 0 and own_new == 0:
        # __new__ has kept the arguments.
        return inst
    slots = stack_alloc(_EXC_INIT_SLOT_COUNT * C_POINTER_SIZE)
    store_ptr(slots, _EXC_INIT_RECEIVER * C_POINTER_SIZE, inst)
    store_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE, null())
    store_ptr(slots, _EXC_INIT_KWARGS * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_exc_init_borrowed_map"), slots)
    status: int = 0
    if ptr_is_null(args) != 0:
        store_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE, py_tuple_new(0))
        if ptr_is_null(load_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE)) != 0:
            status = -1
    else:
        py_incref(args)
        store_ptr(slots, _EXC_INIT_ARGS * C_POINTER_SIZE, args)
    if status == 0:
        status = _exc_init_slots(slots, family)
    return _exception_init_finish(slots, status)


def _type_object_call(args, kwargs, nargs: int, nkwargs: int):
    # ``type`` reached as a value (``kind = type``, ``type(cls)(...)``) shares
    # the owners of the direct type(x) and type(name, bases, namespace)
    # spellings; the generic class path built an instance of type instead.
    if nargs == 1:
        if nkwargs != 0:
            py_raise_owned(py_exc_new(3, cstr("type() takes no keyword arguments")))
            return null()
        value = py_tuple_get(args, 0)
        out = py_type_builtin(value)
        py_decref(value)
        return out
    if nargs != 3:
        py_raise_owned(py_exc_new(3, cstr("type() takes 1 or 3 arguments")))
        return null()
    name = py_tuple_get(args, 0)
    bases = py_tuple_get(args, 1)
    namespace = py_tuple_get(args, 2)
    out = py_class_new_from_objects(name, bases, namespace, kwargs)
    py_decref(namespace)
    py_decref(bases)
    py_decref(name)
    return out


def _descriptor_type_call(args, kwargs, tag: int):
    # Descriptor and float constructors share this owning call frame. Every
    # argument and result keeps a counted lease across callbacks and cleanup.
    borrowed = stack_alloc(_DESCRIPTOR_INPUT_COUNT * C_POINTER_SIZE)
    store_ptr(borrowed, _DESCRIPTOR_ARGS * C_POINTER_SIZE, args)
    store_ptr(borrowed, _DESCRIPTOR_KWARGS * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_descriptor_call_borrowed_map"), borrowed)
    slots = stack_alloc(_DESCRIPTOR_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_DESCRIPTOR_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _DESCRIPTOR_SLOT_COUNT * C_POINTER_SIZE)
    index: int = 0
    while index < _DESCRIPTOR_SLOT_COUNT:
        store_i64(tokens, index * C_POINTER_SIZE, -1)
        index = index + 1
    pcc_gc_frame_enter(global_addr("pcc_descriptor_call_owned_map"), slots)
    status: int = 0
    index = 0
    while index < _DESCRIPTOR_INPUT_COUNT and status == 0:
        token: int = pcc_gc_root_copy_borrowed_lease(
            ptr_add(slots, index * C_POINTER_SIZE),
            ptr_add(borrowed, index * C_POINTER_SIZE),
        )
        store_i64(tokens, index * C_POINTER_SIZE, token)
        if token < 0:
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(7, cstr("descriptor constructor input owner failed")))
            status = -1
        index = index + 1
    if status == 0:
        status = _descriptor_call_body(slots, tokens, tag)
    if py_err_occurred() != 0:
        status = -1
    error = ptr_add(slots, _DESCRIPTOR_ERROR * C_POINTER_SIZE)
    result = ptr_add(slots, _DESCRIPTOR_RESULT * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, _DESCRIPTOR_INPUT_COUNT * C_POINTER_SIZE)
    index = _DESCRIPTOR_KEY
    while index >= 0:
        if index != _DESCRIPTOR_RESULT or status != 0:
            _descriptor_call_clear(slots, tokens, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    token = load_i64(tokens, _DESCRIPTOR_RESULT * C_POINTER_SIZE)
    if token >= 0 and pcc_gc_foreign_lease_release(result, token) != 0:
        pcc_platform_abort()
        return null()
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


@c_abi_export("py_builtin_type_construct")
def py_builtin_type_construct(tag: int, args, kwargs):
    """``T(*args, **kwargs)`` for the builtin int or float type ``tag``: the
    exact value, NEW (int.__new__ and float.__new__ of a subclass)."""
    return _descriptor_type_call(args, kwargs, tag)


@c_abi_export("py_builtin_type_call_one")
def py_builtin_type_call_one(cls, value, handled):
    """``cls(value)`` for the builtin int, str, float or bool: a NEW value,
    or NULL with an error set. Stores 1 in ``handled``, or 0 and returns
    NULL when ``cls`` is another class. The caller owns ``value``.
    """
    store_i64(handled, 0, 1)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_int")) != 0:
        return py_obj_as_int_object(value, 10)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_str")) != 0:
        return py_obj_str(value)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_float")) != 0:
        number: float = py_float_value_of(value)
        if py_err_occurred() != 0:
            return null()
        return py_float_from_f64(number)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_bool")) != 0:
        truth: int = py_obj_truthy(value)
        if py_err_occurred() != 0:
            return null()
        return py_bool_from_bit(truth)
    store_i64(handled, 0, 0)
    return null()


def _metaclass_type_new(metatype, args, kwargs):
    """``type.__new__(metatype, name, bases, namespace, **kwargs)`` for a
    call of a metaclass: the new class records ``metatype`` as its metaclass."""
    nargs: int = 0
    if ptr_is_null(args) == 0:
        nargs = py_tuple_len(args)
    if nargs != 3:
        py_raise_owned(py_exc_new(3, cstr("type.__new__() takes exactly 3 arguments")))
        return null()
    name = py_tuple_get(args, 0)
    bases = py_tuple_get(args, 1)
    namespace = py_tuple_get(args, 2)
    out = py_type_new_from_objects(metatype, name, bases, namespace, kwargs)
    py_decref(namespace)
    py_decref(bases)
    py_decref(name)
    return out


def _raise_class_takes_no_arguments(cls) -> None:
    """object.__new__'s TypeError: "Box() takes no arguments"."""
    class_name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    if ptr_is_null(class_name) != 0:
        class_name = cstr("object")
    message = malloc(strlen(class_name) + 32)
    if ptr_is_null(message) != 0:
        py_raise_owned(py_exc_new(3, cstr("object() takes no arguments")))
        return
    at: int = _cstr_append(message, 0, class_name)
    at = _cstr_append(message, at, cstr("() takes no arguments"))
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))
    free(message)


def _class_call_new(callable_obj, args, kwargs):
    """``cls.__new__(cls, *args)``, or a plain allocation when undefined.

    ``py_class_lookup`` finds only user-declared methods, so a class without
    its own ``__new__`` takes the allocation path unchanged.
    """
    assigned = py_class_new_override(callable_obj)
    if ptr_is_null(assigned) == 0:
        created = _class_call_new_method(assigned, callable_obj, args, kwargs)
        py_decref(assigned)
        return created
    new_method = py_class_lookup(callable_obj, cstr("__new__"))
    if ptr_is_null(new_method) != 0 and py_class_is_str_subclass(callable_obj) != 0:
        return py_str_subclass_new(callable_obj, args, kwargs)
    if ptr_is_null(new_method) != 0 and py_class_derives_type(callable_obj) != 0:
        # A metaclass without a __new__ of its own inherits type.__new__.
        return _metaclass_type_new(callable_obj, args, kwargs)
    if ptr_is_null(new_method) != 0:
        frozen = py_frozenset_subclass_new(callable_obj, args, kwargs)
        if ptr_is_null(frozen) == 0 or py_err_occurred() != 0:
            return frozen
        wrapped = pcc_descriptor_subclass_new(callable_obj, args, kwargs)
        if ptr_is_null(wrapped) == 0 or py_err_occurred() != 0:
            return wrapped
    if ptr_is_null(new_method) != 0 or is_tagged_int(new_method) != 0:
        created = _require_call_result(
            py_instance_new(callable_obj),
            cstr("py_instance_new"),
            cstr("py_instance_new returned NULL without setting an exception"),
        )
        # py_class_mark_exception_subclass set this bit when the class was
        # created. A __new__ of the program passes its own choice of arguments
        # to the builtin class's.
        if (ptr_is_null(created) == 0
                and (load_i32(callable_obj, PYOBJECTHEADER_FLAGS_OFFSET) & _EXCEPTION_SUBCLASS_CLASS_FLAG) != 0):
            return py_exception_new_args(created, args)
        return created
    if load_i32(new_method, 8) != PY_TYPE_FUNC:
        return _require_call_result(
            py_instance_new(callable_obj),
            cstr("py_instance_new"),
            cstr("py_instance_new returned NULL without setting an exception"),
        )
    return _class_call_new_method(new_method, callable_obj, args, kwargs)


def _class_call_new_method(new_method, callable_obj, args, kwargs):
    """``new_method(cls, *args, **kwargs)``."""
    if _type_of(new_method) == PY_TYPE_FUNC:
        created = py_obj_call_method_kwargs(new_method, callable_obj, args, kwargs)
    else:
        # An assigned callable need not be a function. Pass cls explicitly
        # and keep the full object call protocol, including TypeError.
        argc: int = 0
        if ptr_is_null(args) == 0:
            argc = py_tuple_len(args)
        full_args = py_tuple_new(argc + 1)
        if ptr_is_null(full_args) != 0:
            return _require_call_result(
                null(),
                cstr("py_tuple_new"),
                cstr("class __new__ could not allocate its argument tuple"),
            )
        py_tuple_set_item(full_args, 0, callable_obj)
        index: int = 0
        while index < argc:
            item = py_tuple_get(args, index)
            py_tuple_set_item(full_args, index + 1, item)
            py_decref(item)
            index = index + 1
        created = py_obj_call(new_method, full_args, kwargs)
        py_decref(full_args)
    return _require_call_result(
        created,
        cstr("class __new__"),
        cstr("class __new__ returned NULL without setting an exception"),
    )


@c_abi_export("py_obj_call")
def py_obj_call(callable, args, kwargs):
    # Raw compatibility entry. Its existing caller-address contract is not
    # repaired by the slot ABI; keep its semantics while callers migrate.
    return _py_obj_call_body(callable, args, kwargs, 1)


@c_abi_export("py_obj_call_default")
def py_obj_call_default(callable, args, kwargs):
    # Only the slot dispatcher selects this after authoritative special
    # lookup. Inputs have caller-owned address leases for the entire call.
    return _py_obj_call_body(callable, args, kwargs, 0)


def _py_obj_call_body(callable, args, kwargs, include_metaclass: int):
    if ptr_is_null(callable) != 0:
        return py_runtime_error_if_unset(
            cstr("py_obj_call"),
            cstr("py_obj_call received NULL callable"),
        )
    if is_tagged_int(callable) != 0:
        return _raise_not_callable(callable, 2)
    tag: int = load_i32(callable, 8)
    pcc_diagnostics_runtime_log_event_code(7, 8, tag, 0, callable)

    if tag == PY_TYPE_STATICMETHOD:
        func = pcc_gc_load_ptr(callable, ptr_add(callable, PYSTATICMETHODOBJECT_FUNC_OFFSET))
        if include_metaclass == 0:
            return py_obj_call_default(func, args, kwargs)
        return py_obj_call(func, args, kwargs)

    if pcc_capi_type_object_is_callable(callable) != 0:
        # Construction/extension invocation is itself a semantic callee,
        # unlike transparent staticmethod or instance __call__ dispatch.
        # Consume defer here so every internal ordinary call starts sync.
        if py_obj_call_context_is_deferred() != 0:
            if include_metaclass == 0:
                return py_obj_call_default_sync(callable, args, kwargs)
            return py_obj_call_sync(callable, args, kwargs)
        checked_result = pcc_capi_call_type_object(callable, args, kwargs)
        # Keep a fresh non-NULL result out of a polling diagnostic helper.
        if ptr_is_null(checked_result):
            py_runtime_error_if_unset(cstr('pcc_capi_call_type_object'), cstr('pcc_capi_call_type_object returned NULL without setting an exception'))
        return checked_result

    if tag == PY_TYPE_CLASS:  # PY_TYPE_CLASS
        # Construction/extension invocation is itself a semantic callee,
        # unlike transparent staticmethod or instance __call__ dispatch.
        # Consume defer here so every internal ordinary call starts sync.
        if py_obj_call_context_is_deferred() != 0:
            if include_metaclass == 0:
                return py_obj_call_default_sync(callable, args, kwargs)
            return py_obj_call_sync(callable, args, kwargs)
        if include_metaclass != 0:
            metaclass_result = py_class_metaclass_call(callable, args, kwargs)
            if ptr_is_null(metaclass_result) == 0:
                return metaclass_result
            if py_err_occurred() != 0:
                return null()
        nargs: int = 0
        if ptr_is_null(args) == 0:
            nargs = py_tuple_len(args)
        nkwargs: int = 0
        if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
            if _type_of(kwargs) == PY_TYPE_DICT:
                nkwargs = py_dict_len(kwargs)
        if ptr_eq(callable, global_load_ptr("pcc_type_cls_none")) != 0:
            if nargs != 0 or nkwargs != 0:
                py_raise_owned(py_exc_new(3, cstr("NoneType takes no arguments")))
                return null()
            return global_load_ptr("py_None")
        if ptr_eq(callable, global_load_ptr("pcc_type_cls_ellipsis")) != 0:
            if nargs != 0 or nkwargs != 0:
                py_raise_owned(py_exc_new(3, cstr("EllipsisType takes no arguments")))
                return null()
            # This immutable static object cannot move or be reclaimed.
            return global_load_ptr("py_Ellipsis")
        if ptr_eq(callable, global_load_ptr("pcc_type_cls_notimplemented")) != 0:
            if nargs != 0 or nkwargs != 0:
                py_raise_owned(py_exc_new(3, cstr("NotImplementedType takes no arguments")))
                return null()
            return global_load_ptr("py_NotImplemented")
        if ptr_eq(callable, global_load_ptr("pcc_type_cls_builtin_function")) != 0:
            py_raise_owned(py_exc_new(3, cstr("cannot create 'builtin_function_or_method' instances")))
            return null()
        if (load_i32(callable, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            if nargs == 1 and nkwargs == 0:
                frozen = py_frozendict_snapshot(callable, args)
                if ptr_is_null(frozen) == 0 or py_err_occurred() != 0:
                    return frozen
            view_kind: int = py_dict_view_class_kind(callable)
            if view_kind == 0:
                py_raise_owned(py_exc_new(3, cstr("cannot create 'dict_keys' instances")))
                return null()
            if view_kind == 1:
                py_raise_owned(py_exc_new(3, cstr("cannot create 'dict_values' instances")))
                return null()
            if view_kind == 2:
                py_raise_owned(py_exc_new(3, cstr("cannot create 'dict_items' instances")))
                return null()
        if ptr_eq(callable, global_load_ptr("pcc_type_cls_function")) != 0:
            function_new = py_class_lookup(callable, cstr("__new__"))
            if ptr_is_null(function_new) == 0:  # _types is linked
                return _class_call_new_method(function_new, callable, args, kwargs)
            if nargs == 0 and nkwargs == 0:
                py_raise_owned(py_exc_new(3, cstr("function() missing required argument 'code' (pos 1)")))
            else:
                py_raise_owned(py_exc_new(3, cstr("function() argument 'code' must be code")))
            return null()
        if ptr_eq(callable, global_load_ptr("pcc_type_cls_method")) != 0:
            return _method_type_call(args, nargs, nkwargs)
        descriptor_tag: int = py_builtin_type_class_tag(callable)
        if (descriptor_tag == PY_TYPE_STATICMETHOD
                or descriptor_tag == PY_TYPE_CLASSMETHOD
                or descriptor_tag == PY_TYPE_PROPERTY):
            return _descriptor_type_call(args, kwargs, descriptor_tag)
        if descriptor_tag == PY_TYPE_CLASS:
            return _type_object_call(args, kwargs, nargs, nkwargs)
        if descriptor_tag == PY_TYPE_WEAKREF:
            return py_weakref_type_call(args, kwargs)
        # int, float, str, dict, bytes, bytearray and complex parse their
        # arguments in the leased constructor frame; bool, list, tuple and
        # set take at most one positional argument.
        if descriptor_tag == PY_TYPE_FLOAT or _constructor_tag(descriptor_tag) != 0:
            return _descriptor_type_call(args, kwargs, descriptor_tag)
        owner = null()
        if descriptor_tag == PY_TYPE_BOOL:
            owner = cstr("bool")
        elif descriptor_tag == PY_TYPE_LIST:
            owner = cstr("list")
        elif descriptor_tag == PY_TYPE_TUPLE:
            owner = cstr("tuple")
        elif descriptor_tag == PY_TYPE_SET:
            owner = cstr("set")
        elif descriptor_tag == -6:
            owner = cstr("frozenset")
        if ptr_is_null(owner) == 0:
            if nkwargs != 0:
                keyword_message = stack_alloc(64)
                keyword_end: int = _cstr_append(keyword_message, 0, owner)
                keyword_end = _cstr_append(keyword_message, keyword_end, cstr("() takes no keyword arguments"))
                store_i8(keyword_message, keyword_end, 0)
                py_raise_owned(py_exc_new(3, keyword_message))
                return null()
            if nargs > 1:
                return _builtin_arity_error(owner, 1, nargs)
            arg = null()
            if nargs == 1:
                arg = py_tuple_get(args, 0)
            out = null()
            if descriptor_tag == PY_TYPE_BOOL:
                truth: int = 0
                if ptr_is_null(arg) == 0:
                    truth = py_obj_truthy(arg)
                out = py_bool_from_bit(truth)
            elif descriptor_tag == PY_TYPE_LIST:
                out = py_list_new(0)
                if ptr_is_null(out) == 0 and ptr_is_null(arg) == 0:
                    py_list_extend(out, arg)
                    if py_err_occurred() != 0:
                        py_decref(out)
                        out = null()
            elif descriptor_tag == PY_TYPE_SET:
                if ptr_is_null(arg) != 0:
                    out = py_set_new()
                else:
                    out = py_set_from_iterable(arg)
            elif descriptor_tag == -6:
                if ptr_is_null(arg) != 0:
                    out = py_frozenset_new()
                else:
                    out = py_frozenset_from_iterable(arg)
            else:
                if ptr_is_null(arg) != 0:
                    out = py_tuple_new(0)
                elif _type_of(arg) == PY_TYPE_TUPLE:
                    py_incref(arg)
                    out = arg
                else:
                    items = py_list_new(0)
                    if ptr_is_null(items) == 0:
                        py_list_extend_items(items, arg)
                        if py_err_occurred() == 0:
                            out = py_tuple_from_list(items)
                        py_decref(items)
            _require_call_result(
                out,
                cstr("native builtin constructor"),
                cstr(
                    "native builtin constructor returned NULL without setting an exception"
                ),
            )
            if ptr_is_null(arg) == 0:
                py_decref(arg)
            return out
        exception_tag: int = _builtin_exception_class_tag(callable)
        if nkwargs != 0 and exception_tag >= 0:
            return _builtin_exception_call_keywords(callable, args, nargs, kwargs)
        if nkwargs == 0 and exception_tag >= 0:
            return _builtin_exception_call(callable, args, nargs)
        # CPython: ``obj = cls.__new__(cls, *args)`` first.  Going straight
        # to py_instance_new skipped every user ``__new__``, so interning and
        # singleton classes handed back a fresh object each call -- and a
        # ``__new__`` that reads ``cls._cache`` ran against a class that had
        # never been passed in.
        if py_class_is_tuple_subclass(callable) != 0:
            return py_tuple_class_call(callable, args, kwargs)
        if ptr_eq(callable, global_load_ptr("pcc_slice_cls")) != 0:
            return _slice_call(args, kwargs)
        adapter: int = py_iter_adapter_class_kind(callable)
        if adapter >= 0:
            # map, filter, zip, enumerate, reversed: CPython's argument rules.
            return py_iter_adapter_call(adapter, args, kwargs)
        if nargs == 1 and nkwargs == 0 and ptr_is_null(global_load_ptr("pcc_type_cls_bytearray")) == 0:
            source = pcc_gc_load_ptr(args, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))
            if ptr_is_null(source) == 0 and _type_of(source) == PY_TYPE_BYTES:
                made = py_bytearray_subclass_from_bytes(callable, source)
                if ptr_is_null(made) == 0 or py_err_occurred() != 0:
                    return made
        if (nargs != 0 or nkwargs != 0) and py_class_takes_no_arguments(callable) != 0:
            _raise_class_takes_no_arguments(callable)
            return null()
        inst = _class_call_new(callable, args, kwargs)
        if ptr_is_null(inst) != 0:
            return null()
        made_class = _constructed_class(inst, callable)
        if ptr_is_null(made_class) != 0:
            # ``__new__`` returned something else; CPython skips ``__init__``
            # and hands that object back untouched.
            return inst
        if py_class_init_is_assigned(made_class) != 0:
            if py_class_assigned_init(inst, made_class, args, kwargs) != 0:
                py_decref(inst)
                return null()
            return inst
        init_method = py_class_lookup(made_class, cstr("__init__"))
        if (ptr_is_null(init_method) != 0
                and (load_i32(made_class, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0):
            # A search that ends at dict finds no __init__: dict's own fills
            # the new instance's items.
            if _dict_subclass_default_init(inst, args, kwargs) != 0:
                py_decref(inst)
                return null()
            return inst
        if ptr_is_null(init_method) == 0:
            if _type_of(init_method) == PY_TYPE_FUNC:
                out = py_obj_call_method_kwargs(init_method, inst, args, kwargs)
                if ptr_is_null(out) != 0:
                    py_decref(inst)
                    return _require_call_result(
                        null(), cstr("class __init__"),
                        cstr("class __init__ returned NULL without setting an exception"),
                    )
                if ptr_eq(out, global_load_ptr("py_None")) == 0:
                    py_raise_type_named_error(cstr("__init__() should return None, not '"), out, cstr("'"))
                    py_decref(out)
                    py_decref(inst)
                    return null()
                py_decref(out)
        elif (load_i32(made_class, PYOBJECTHEADER_FLAGS_OFFSET) & _EXCEPTION_SUBCLASS_CLASS_FLAG) != 0:
            return _exception_base_init(inst, made_class, args, kwargs)
        return inst
    if tag == PY_TYPE_FUNC:  # PY_TYPE_FUNC
        # A compiled function, or a bound method of one, takes its arguments
        # from a frame, without the tuple that a binder makes.
        handled = stack_alloc(8)
        checked_result = py_func_try_vector_call_keywords(callable, null(), args, kwargs, null(), handled)
        if load_i64(handled, 0) != 0:
            return checked_result
        checked_result = py_func_call_kwargs(callable, args, kwargs)
        # Keep a fresh non-NULL result out of a polling diagnostic helper.
        if ptr_is_null(checked_result):
            py_runtime_error_if_unset(cstr('py_func_call_kwargs'), cstr('py_func_call_kwargs returned NULL without setting an exception'))
        return checked_result
    if tag == PY_TYPE_WEAKREF:  # PY_TYPE_WEAKREF
        return py_weakref_call_object(callable, args, kwargs)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # Construction/extension invocation is itself a semantic callee,
        # unlike transparent staticmethod or instance __call__ dispatch.
        # Consume defer here so every internal ordinary call starts sync.
        if py_obj_call_context_is_deferred() != 0:
            if include_metaclass == 0:
                return py_obj_call_default_sync(callable, args, kwargs)
            return py_obj_call_sync(callable, args, kwargs)
        checked_result = pcc_capi_call_cext_object(callable, args, kwargs)
        # Keep a fresh non-NULL result out of a polling diagnostic helper.
        if ptr_is_null(checked_result):
            py_runtime_error_if_unset(cstr('pcc_capi_call_cext_object'), cstr('pcc_capi_call_cext_object returned NULL without setting an exception'))
        return checked_result
    if include_metaclass != 0 and _is_instance_tag(tag) != 0:
        cls = pcc_gc_load_ptr(
            callable, ptr_add(callable, PYINSTANCEOBJECT_CLS_OFFSET)
        )
        method = py_class_lookup(cls, cstr("__call__"))
        if ptr_is_null(method) == 0:
            checked_result = _dispatch_call_method_with_args(method, callable, args, kwargs)
            # Keep a fresh non-NULL result out of a polling diagnostic helper.
            if ptr_is_null(checked_result):
                py_runtime_error_if_unset(cstr('instance __call__'), cstr('instance __call__ returned NULL without setting an exception'))
            return checked_result
    return _raise_not_callable(callable, tag)


@c_abi_export("py_obj_call_method1")
def py_obj_call_method1(o, name, arg):
    if ptr_is_null(o) != 0:
        return py_runtime_error_if_unset(
            cstr("py_obj_call_method1"),
            cstr("py_obj_call_method1 received NULL object"),
        )
    if ptr_is_null(name) != 0:
        return py_runtime_error_if_unset(
            cstr("py_obj_call_method1"),
            cstr("py_obj_call_method1 received NULL method name"),
        )
    if ptr_is_null(arg) != 0:
        return py_runtime_error_if_unset(
            cstr("py_obj_call_method1"),
            cstr("py_obj_call_method1 received NULL argument"),
        )
    method = py_obj_getattr(o, name)
    if ptr_is_null(method) != 0:
        return _require_call_result(
            null(),
            cstr("py_obj_getattr"),
            cstr("py_obj_getattr returned NULL without setting an exception"),
        )
    args = py_tuple_new(2)
    if ptr_is_null(args) != 0:
        _require_call_result(
            null(),
            cstr("py_tuple_new"),
            cstr("py_obj_call_method1 could not allocate its argument tuple"),
        )
        py_decref(method)
        return null()
    py_tuple_set_item(args, 0, o)
    py_tuple_set_item(args, 1, arg)
    out = py_obj_call(method, args, global_load_ptr("py_None"))
    _require_call_result(
        out,
        cstr("py_obj_call"),
        cstr(
            "py_obj_call_method1 callee returned NULL without setting an exception"
        ),
    )
    py_decref(method)
    py_decref(args)
    return out


def _dict_subclass_default_init(inst, args, kwargs) -> int:
    """Run dict.__init__(inst, *args, **kwargs) on a dict subclass instance."""
    init = py_dict_subclass_getattr(inst, cstr("__init__"))
    if ptr_is_null(init) != 0:
        _require_call_result(null(), cstr("dict.__init__"),
                             cstr("dict subclass has no native dict.__init__"))
        return -1
    out = py_obj_call(init, args, kwargs)
    py_decref(init)
    if ptr_is_null(out) != 0:
        return -1
    py_decref(out)
    return 0


def _builtin_subclass_instance(o, cls, tag: int) -> int:
    """Whether ``o`` instantiates a user subclass of the builtin type ``cls``.

    An instance of ``class D(dict)`` carries its own class, whose MRO names
    the builtin type object; any other value answers by its own tag.
    """
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        return py_isinstance(o, cls)
    return 0


@c_abi_export("py_param_annotation_check")
def py_param_annotation_check(value, expected: int, allow_none: int, function_name, param_name):
    """The contract of a parameter annotated with a builtin type.

    Compiled code calls this when its inline exact-tag test fails. The value
    passes as an instance of the builtin type with tag ``expected`` or of a
    subclass (bool for int, a C extension subclass too), or as None when the
    parameter's default is None. Returns a non-NULL marker; NULL with
    ``f() argument 'x' must be str, not int`` raised as TypeError.
    """
    marker = global_load_ptr("py_None")
    if ptr_is_null(value) != 0:
        # Runtime-internal NULL arguments keep their established meaning.
        return marker
    tag: int = _type_of(value)
    if tag == expected:
        return marker
    if expected == PY_TYPE_INT and tag == PY_TYPE_BOOL:
        return marker
    if allow_none != 0 and ptr_eq(value, marker) != 0:
        return marker
    cls = _builtin_type_class_for_tag(expected)
    if ptr_is_null(cls) == 0:
        matched: int = _obj_isinstance(value, cls, 0)
        py_decref(cls)
        if matched < 0:
            return null()
        if matched != 0:
            return marker
    message = stack_alloc(400)
    at: int = _cstr_append_limited(message, 0, function_name, 120)
    at = _cstr_append(message, at, cstr("() argument '"))
    at = _cstr_append_limited(message, at, param_name, 80)
    at = _cstr_append(message, at, cstr("' must be "))
    at = _cstr_append(message, at, _builtin_type_name_for_tag(expected))
    at = _cstr_append(message, at, cstr(", not "))
    at = _constructor_append_type_name(message, at, value)
    store_i8(message, at, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


def _cstr_append_limited(buf, at: int, text, limit: int) -> int:
    """``_cstr_append`` of at most ``limit`` bytes of ``text``."""
    index: int = 0
    while index < limit:
        ch: int = load_i8(text, index)
        if ch == 0:
            return at
        store_i8(buf, at, ch)
        at = at + 1
        index = index + 1
    return at


def _builtin_type_name_for_tag(tag: int):
    if tag == PY_TYPE_INT:
        return cstr("int")
    if tag == PY_TYPE_FLOAT:
        return cstr("float")
    if tag == PY_TYPE_STR:
        return cstr("str")
    if tag == PY_TYPE_LIST:
        return cstr("list")
    if tag == PY_TYPE_DICT:
        return cstr("dict")
    if tag == PY_TYPE_TUPLE:
        return cstr("tuple")
    if tag == PY_TYPE_SET:
        return cstr("set")
    if tag == PY_TYPE_BYTES:
        return cstr("bytes")
    if tag == PY_TYPE_BYTEARRAY:
        return cstr("bytearray")
    if tag == PY_TYPE_BOOL:
        return cstr("bool")
    return cstr("object")


py_abc_instance_check = extern("py_abc_instance_check", (c_ptr, c_ptr), c_int64)
py_abc_subclass_check = extern("py_abc_subclass_check", (c_ptr, c_ptr), c_int64)


def _class_is_plain_abc(cls) -> int:
    """Whether class ``cls`` has abc.ABCMeta itself as its metaclass, whose
    checks the runtime calls without a Python call. A metaclass derived from
    ABCMeta is asked like any other."""
    bits: int = atomic_load_i64(global_addr("pcc_abc_metaclass_bits"), 0, "acquire")
    if bits == 0:
        return 0
    metaclass = pcc_gc_load_ptr(cls, ptr_add(cls, PYCLASSOBJECT_METACLASS_OFFSET))
    return 1 if ptr_to_int(metaclass) == bits else 0


def _instance_special_check(checker, obj, name) -> int:
    """isinstance's ``__instancecheck__`` and issubclass's ``__subclasscheck__``
    of a classinfo that is an instance, or a class whose metaclass is not
    type: CPython looks the method up on ``type(checker)`` and returns the
    truth of ``checker.<name>(obj)``. -2 when ``type(checker)`` defines no
    such method (type's own check is the caller's), -1 with the exception."""
    if is_tagged_int(checker) != 0:
        return -2
    tag: int = load_i32(checker, 8)
    metaclass = null()
    if tag == PY_TYPE_CLASS:
        # NULL when the metaclass is type: CPython skips the lookup for an
        # exact type ("we know what type's __instancecheck__ does").
        metaclass = py_class_metaclass(checker)
        if ptr_is_null(metaclass) != 0:
            return -2
        owner = metaclass
    elif _is_instance_tag(tag) != 0:
        owner = pcc_gc_load_ptr(checker, ptr_add(checker, PYINSTANCEOBJECT_CLS_OFFSET))
    else:
        return -2
    method = py_class_lookup(owner, name)
    if ptr_is_null(method) != 0:
        if ptr_is_null(metaclass) == 0:
            py_decref(metaclass)
        return -2
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        if ptr_is_null(metaclass) == 0:
            py_decref(metaclass)
        return -1
    py_tuple_set_item(args, 0, obj)
    result = _dispatch_call_method_with_args(method, checker, args, null())
    py_decref(args)
    if ptr_is_null(metaclass) == 0:
        py_decref(metaclass)
    if ptr_is_null(result) != 0:
        return -1
    truth: int = py_obj_truthy(result)
    py_decref(result)
    if py_err_occurred() != 0:
        return -1
    return truth


@c_abi_export("py_obj_isinstance")
def py_obj_isinstance(o, cls) -> int:
    return _obj_isinstance(o, cls, 1)


@c_abi_export("py_obj_isinstance_real")
def py_obj_isinstance_real(o, cls) -> int:
    """type.__instancecheck__: isinstance without asking any
    ``__instancecheck__`` (CPython's _PyObject_RealIsInstance)."""
    return _obj_isinstance(o, cls, 0)


# What isinstance knows of a class, in the bits from 16 on of its
# PYCLASSOBJECT_STORE_HOOKS_OFFSET word: 0 nothing yet, 1 to 8 the class of the
# values with the type tag 0 to 7, _CHECK_ALL that _instance_of_class has to
# look, and _CHECK_MRO that the class is none of the runtime's own.
_CHECK_SHIFT = 16
_CHECK_ALL = 62
_CHECK_MRO = 63


def _isinstance_known(o, cls) -> int:
    """isinstance(o, cls) for a class and an object that need none of the
    questions of _instance_of_class, and -1 for others.

    A class without a metaclass has no ``__instancecheck__``. If it is none of
    the runtime's own, a value of a builtin type is no instance of it. A builtin
    value has the class of its tag, and an object is an instance of the classes
    in the MRO of its own. pcc/proof/class_check.py: the same answers.
    """
    kind: int = (load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) >> 16) & 63
    if kind == 0:
        _note_class_check(cls)
        return -1
    if kind == 62 or ptr_is_null(load_ptr(cls, PYCLASSOBJECT_METACLASS_OFFSET)) == 0:
        return -1
    tag: int = _type_of(o)
    if tag <= PY_TYPE_SET:
        if kind == 63:
            return 0
        return 1 if tag + 1 == kind or (tag == PY_TYPE_BOOL and kind == PY_TYPE_INT + 1) else 0
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return -1
    # An object of a class that derives from the one of None, of a bool or of
    # a str: the whole look has another question for it.
    member: int = -1 if kind <= PY_TYPE_BOOL + 1 or kind == PY_TYPE_STR + 1 else 1
    own = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_eq(own, cls) != 0:
        return member
    count: int = load_i32(own, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(own, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    hooks: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(own, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(owner, cls) != 0:
            return member
        hooks = hooks | load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET)
        index = index + 1
    # A class that answers for ``__class__`` (py_class.py, _ANSWERS_CLASS) may
    # claim another one.
    return 0 if (hooks & 128) == 0 else -1


def _note_class_check(cls) -> None:
    tag: int = py_builtin_type_class_tag(cls)
    kind: int = _CHECK_ALL
    if tag == -2:
        kind = _CHECK_MRO
    elif tag >= PY_TYPE_NONE and tag <= PY_TYPE_TUPLE:
        kind = tag + 1
    atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, kind << _CHECK_SHIFT, "relaxed")


@c_abi_export("py_obj_isinstance_any")
def py_obj_isinstance_any(o, classes, count: int) -> int:
    """isinstance(o, (a, b, c)) with the values that such a tuple would have.

    The caller owns ``o`` but only has to have read the values. No code runs
    between that and the questions here that _isinstance_known answers, so
    each value still is what it was. Another question can run code that ends
    a class, and the values that are left get a reference before it."""
    index: int = 0
    while index < count:
        known: int = _isinstance_at_once(o, load_ptr(classes, index * C_POINTER_SIZE))
        if known > 0:
            return 1
        if known < 0:
            return _isinstance_any_asked(o, ptr_add(classes, index * C_POINTER_SIZE), count - index)
        index = index + 1
    return 0


def _isinstance_any_asked(o, classes, count: int) -> int:
    index: int = 0
    while index < count:
        py_incref(load_ptr(classes, index * C_POINTER_SIZE))
        index = index + 1
    matched: int = 0
    index = 0
    while index < count and matched == 0:
        matched = _obj_isinstance(o, load_ptr(classes, index * C_POINTER_SIZE), 1)
        index = index + 1
    index = 0
    while index < count:
        py_decref(load_ptr(classes, index * C_POINTER_SIZE))
        index = index + 1
    return matched


def _isinstance_at_once(o, cls) -> int:
    """What isinstance says of the class without running code, or -1."""
    if ptr_is_null(o) != 0:
        return 0
    if ptr_is_null(cls) != 0:
        # Internal callers use NULL for an uninitialized lazy class cache
        # (e.g. CodeType). Python None is a non-NULL object.
        return 0
    if is_tagged_int(cls) == 0 and load_i32(cls, 8) == PY_TYPE_CLASS:
        return _isinstance_known(o, cls)
    return -1


def _obj_isinstance(o, cls, hooks: int) -> int:
    """isinstance(o, cls); ``hooks`` 0 skips every ``__instancecheck__``."""
    known: int = _isinstance_at_once(o, cls)
    if known >= 0:
        return known
    # The rest is a function of its own: it saves registers and has a frame.
    return _isinstance_asked(o, cls, hooks)


def _isinstance_asked(o, cls, hooks: int) -> int:
    if is_tagged_int(cls) != 0:
        py_raise_owned(py_exc_new(3, cstr("isinstance() arg 2 must be a type, a tuple of types, or a union")))
        return -1
    if load_i32(cls, 8) == PY_TYPE_TUPLE:
        # The caller owns the tuple, and the tuple its items.
        count: int = load_i64(cls, PYTUPLEOBJECT_LEN_OFFSET)
        index: int = 0
        while index < count:
            candidate = pcc_gc_load_ptr(cls, ptr_add(cls, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
            matched: int = _obj_isinstance(o, candidate, hooks)
            if matched != 0:
                return matched
            index += 1
        return 0
    if load_i32(cls, 8) != PY_TYPE_CLASS:  # PY_TYPE_CLASS
        if pcc_capi_is_type_object_value(cls) != 0:
            # An extension instance matches its type and every tp_base above
            # it (PyObject_TypeCheck); other values are never instances of a
            # C extension type here.
            if is_tagged_int(o) == 0 and pcc_capi_is_cext_type_tag(load_i32(o, 8)) != 0:
                cext_matched: int = pcc_capi_type_object_issubclass(pcc_capi_cext_type_for_object(o), cls)
                if cext_matched != 0 or pcc_capi_type_has_class(cls) == 0:
                    return cext_matched
            elif is_tagged_int(o) == 0 and pcc_capi_is_type_object_value(o) != 0:
                # A C class is an instance of its metatype (type by default).
                return pcc_capi_type_object_issubclass(pcc_capi_type(o), cls)
            if pcc_capi_type_has_class(cls) == 0:
                return 0
            # A builtin token or a pcc class's type object stands for its
            # class.
            klass = pcc_capi_type_to_class(cls)
            class_matched: int = _obj_isinstance(o, klass, hooks)
            py_decref(klass)
            return class_matched
        union_args = _type_union_args(cls)
        if ptr_is_null(union_args) == 0:
            # A union of types checks its members (isinstance(x, int | str)).
            union_matched: int = _obj_isinstance(o, union_args, hooks)
            py_decref(union_args)
            return union_matched
        if py_err_occurred() != 0:
            return -1
        if hooks != 0:
            special: int = _instance_special_check(cls, o, cstr("__instancecheck__"))
            if special != -2:
                return special
        py_raise_owned(py_exc_new(3, cstr("isinstance() arg 2 must be a type, a tuple of types, or a union")))
        return -1
    # CPython's quick test: an instance of exactly cls, before any hook.
    if is_tagged_int(o) == 0 and _is_instance_tag(load_i32(o, 8)) != 0:
        if ptr_eq(pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)), cls) != 0:
            return 1
    # A metaclass's __instancecheck__ decides for its classes.
    if hooks != 0:
        if _class_is_plain_abc(cls) != 0:
            return py_abc_instance_check(cls, o)
        class_special: int = _instance_special_check(cls, o, cstr("__instancecheck__"))
        if class_special != -2:
            return class_special
    matched: int = _instance_of_class(o, cls)
    if matched != 0 or _answers_dunder_class(o) == 0:
        return matched
    # object_isinstance: the class that the object says it has counts too.
    claimed = py_obj_getattr_maybe(o, cstr("__class__"))
    if ptr_is_null(claimed) != 0:
        if py_err_occurred() == 0:
            return 0
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:  # AttributeError
            return -1
        py_clear_exception()
        return 0
    if is_tagged_int(claimed) == 0 and load_i32(claimed, 8) == PY_TYPE_CLASS:
        matched = _obj_issubclass(claimed, cls, 0)
    py_decref(claimed)
    return matched


def _instance_of_class(o, cls) -> int:
    """Whether the type of ``o`` is class ``cls`` or derives from it."""
    # Every Python value, including tagged integers and class objects, is an
    # object. Those values do not carry an instance-class/MRO payload.
    if ptr_eq(cls, global_load_ptr("py_object_root_cache")) != 0:
        return 1
    if is_tagged_int(o) == 0 and pcc_capi_is_cext_type_tag(load_i32(o, 8)) != 0:
        # An instance of a C class whose bases include pcc classes (a class
        # a metatype's type_new made, such as upb's messages).  No match
        # falls through: an ABC may still claim it.
        native_match: int = pcc_capi_type_native_base_issubclass(
            pcc_capi_cext_type_for_object(o), cls
        )
        if native_match != 0:
            return native_match
    tag: int = _type_of(o)
    if tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        # Iterator classes share one tag: compare the class itself. No match
        # falls through, since an ABC (Iterator) may still claim it.
        iter_cls = _iter_type_class(o)
        iter_matched: int = ptr_eq(iter_cls, cls)
        if ptr_is_null(iter_cls) == 0:
            py_decref(iter_cls)
        if iter_matched != 0:
            return 1
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_type")) != 0:
        if tag == PY_TYPE_CLASS:
            return 1
        return pcc_capi_is_type_object_value(o)
    if tag == PY_TYPE_COROUTINE and ptr_eq(py_coroutine_class(), cls) != 0:
        return 1
    if tag == PY_TYPE_FILE:
        # The file classes share one tag too.
        if _file_class_derives(py_file_type_kind(o), cls) != 0:
            return 1
    if _is_sync_tag(tag) != 0:
        own = py_threading_class_of(o)
        if ptr_is_null(own) == 0:
            derives: int = _class_derives(own, cls)
            py_decref(own)
            return derives
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_ellipsis")) != 0:
        return 1 if tag == PY_TYPE_ELLIPSIS else 0
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_notimplemented")) != 0:
        return 1 if tag == PY_TYPE_NOTIMPLEMENTED else 0
    if tag == PY_TYPE_FUNC and ptr_is_null(cls) == 0:
        wanted: int = py_builtin_type_class_tag(cls)
        if wanted == PY_TYPE_FUNC or wanted == -4 or wanted == -5 or wanted == -7 or wanted == -8 or wanted == -9:
            return 1 if _func_type_tag(o) == wanted else 0
    if (ptr_eq(cls, global_load_ptr("pcc_type_cls_function")) != 0
            or ptr_eq(cls, global_load_ptr("pcc_type_cls_builtin_function")) != 0
            or ptr_eq(cls, global_load_ptr("pcc_type_cls_method")) != 0
            or ptr_eq(cls, global_load_ptr("pcc_type_cls_wrapper_descriptor")) != 0
            or ptr_eq(cls, global_load_ptr("pcc_type_cls_method_wrapper")) != 0
            or ptr_eq(cls, global_load_ptr("pcc_type_cls_method_descriptor")) != 0):
        return 0
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_staticmethod")) != 0:
        if tag == PY_TYPE_STATICMETHOD:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_classmethod")) != 0:
        if tag == PY_TYPE_CLASSMETHOD:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_property")) != 0:
        if tag == PY_TYPE_PROPERTY:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_bool")) != 0:
        return 1 if tag == PY_TYPE_BOOL else 0
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_int")) != 0:
        if tag == PY_TYPE_BOOL or tag == PY_TYPE_INT:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_float")) != 0:
        if tag == PY_TYPE_FLOAT:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_str")) != 0:
        return py_str_check(o)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_list")) != 0:
        if tag == PY_TYPE_LIST:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_dict")) != 0:
        if tag == PY_TYPE_DICT:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_tuple")) != 0:
        if tag == PY_TYPE_TUPLE:
            return 1
        return _builtin_subclass_instance(o, cls, tag)
    # The remaining value classes match their own tag; anything else (a user
    # subclass instance, say) keeps the MRO check below.
    cls_tag: int = py_builtin_type_class_tag(cls)
    if cls_tag == PY_TYPE_SET or cls_tag == -6:
        if tag == PY_TYPE_SET and _set_kind_is(o, cls_tag) != 0:
            return 1
    elif cls_tag == PY_TYPE_COMPLEX or cls_tag == PY_TYPE_BYTES:
        if tag == cls_tag:
            return 1
    elif (cls_tag == PY_TYPE_BYTEARRAY or cls_tag == PY_TYPE_MEMORYVIEW or cls_tag == PY_TYPE_NONE
            or cls_tag == PY_TYPE_WEAKREF):
        if tag == cls_tag:
            return 1
    if tag == PY_TYPE_CLASS:
        # A class is an instance of its metaclass and of that metaclass's
        # bases. No match falls through: an ABC may still claim it.
        metaclass = py_class_metaclass(o)
        if ptr_is_null(metaclass) == 0:
            meta_matched: int = _obj_issubclass(metaclass, cls, 0)
            py_decref(metaclass)
            if meta_matched != 0:
                return meta_matched
    pcc_diagnostics_runtime_log_event_code(7, 9, _type_of(o), _type_of(cls), o)
    return py_isinstance(o, cls)


@c_abi_export("py_obj_issubclass")
def py_obj_issubclass(derived, cls) -> int:
    return _obj_issubclass(derived, cls, 1)


@c_abi_export("py_obj_issubclass_real")
def py_obj_issubclass_real(derived, cls) -> int:
    """type.__subclasscheck__: issubclass without asking any
    ``__subclasscheck__`` (CPython's _PyObject_RealIsSubclass)."""
    return _obj_issubclass(derived, cls, 0)


def _obj_issubclass(derived, cls, hooks: int) -> int:
    """issubclass(derived, cls); ``hooks`` 0 skips every ``__subclasscheck__``
    (and the tuple and union forms, which only the hooked call takes)."""
    # An empty tuple has no candidate to validate, even for an invalid first
    # argument. Nonempty/nested tuples validate in their short-circuit order.
    if hooks != 0 and ptr_is_null(cls) == 0 and is_tagged_int(cls) == 0:
        union_args = _type_union_args(cls)
        if ptr_is_null(union_args) == 0:
            union_matched: int = _obj_issubclass(derived, union_args, hooks)
            py_decref(union_args)
            return union_matched
        if py_err_occurred() != 0:
            return -1
        if load_i32(cls, 8) == PY_TYPE_TUPLE:
            count: int = py_tuple_len(cls)
            index: int = 0
            while index < count:
                candidate = py_tuple_get(cls, index)
                matched: int = _obj_issubclass(derived, candidate, hooks)
                py_decref(candidate)
                if matched != 0:
                    return matched
                index += 1
            return 0
        if ptr_is_null(derived) == 0:
            if load_i32(cls, 8) == PY_TYPE_CLASS and _class_is_plain_abc(cls) != 0:
                return py_abc_subclass_check(cls, derived)
            special: int = _instance_special_check(cls, derived, cstr("__subclasscheck__"))
            if special != -2:
                return special
    if ptr_is_null(derived) != 0 or is_tagged_int(derived) != 0:
        py_raise_owned(py_exc_new(3, cstr("issubclass() arg 1 must be a class")))
        return -1
    derived_is_capi_type: int = pcc_capi_is_type_object_value(derived)
    if derived_is_capi_type == 0 and load_i32(derived, 8) != PY_TYPE_CLASS:  # PY_TYPE_CLASS
        py_raise_owned(py_exc_new(3, cstr("issubclass() arg 1 must be a class")))
        return -1
    if ptr_is_null(cls) != 0 or is_tagged_int(cls) != 0:
        py_raise_owned(py_exc_new(3, cstr("issubclass() arg 2 must be a class, a tuple of classes, or a union")))
        return -1
    cls_is_capi_type: int = pcc_capi_is_type_object_value(cls)
    if cls_is_capi_type == 0 and load_i32(cls, 8) != PY_TYPE_CLASS:  # PY_TYPE_CLASS
        py_raise_owned(py_exc_new(3, cstr("issubclass() arg 2 must be a class, a tuple of classes, or a union")))
        return -1
    # A builtin token or a pcc class's type object stands for its class.
    if derived_is_capi_type != 0 and pcc_capi_type_has_class(derived) != 0:
        derived_class = pcc_capi_type_to_class(derived)
        derived_matched: int = _obj_issubclass(derived_class, cls, hooks)
        py_decref(derived_class)
        return derived_matched
    if cls_is_capi_type != 0 and pcc_capi_type_has_class(cls) != 0:
        cls_class = pcc_capi_type_to_class(cls)
        cls_matched: int = _obj_issubclass(derived, cls_class, hooks)
        py_decref(cls_class)
        return cls_matched
    # Validate derived before this universal match, including extension types.
    if ptr_eq(cls, global_load_ptr("py_object_root_cache")) != 0:
        return 1
    if derived_is_capi_type != 0 or cls_is_capi_type != 0:
        if derived_is_capi_type != 0 and cls_is_capi_type == 0:
            builtin_token = pcc_capi_builtin_type_token(cls)
            if ptr_is_null(builtin_token) == 0 and ptr_eq(builtin_token, cls) == 0:
                # A builtin class such as type: its C-API token's subtypes.
                return pcc_capi_type_object_issubclass(derived, builtin_token)
            return pcc_capi_type_native_base_issubclass(derived, cls)
        if derived_is_capi_type == 0:
            return 0
        return pcc_capi_type_object_issubclass(derived, cls)
    derived = derived
    cls = cls
    if ptr_eq(derived, cls) != 0:
        return 1
    n_mro: int = load_i32(derived, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(derived, PYCLASSOBJECT_MRO_OFFSET)
    i: int = 0
    while i < n_mro:
        candidate = pcc_gc_load_ptr(
            derived, ptr_add(mro, i * C_POINTER_SIZE)
        )
        if ptr_eq(candidate, cls) != 0:
            return 1
        i += 1
    return 0
