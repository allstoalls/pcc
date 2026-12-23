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
from pcc.extern import (
    extern,
    c_abi_export,
    c_ptr,
    c_int32,
    c_int64,
    c_void,
)
from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_MEMORYVIEW,
    PY_FLAG_CLASS_ATTRS_EXPOSED,
    PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_FLAG_CLASS_SLOTS_ONLY,
    PY_FLAG_FUNC_BUILTIN,
    PY_TYPE_NONE,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_NOTIMPLEMENTED,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
)
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_FUNC_TRANSPARENT_CALL,
    C_POINTER_SIZE,
    DICTENTRY_KEY_OFFSET,
    DICTENTRY_SIZE,
    DICTENTRY_VALUE_OFFSET,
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
    PYCLASSOBJECT_SIZE,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET,
    PYDICTOBJECT_ENTRIES_OFFSET,
    PYDICTOBJECT_ENTRIES_USED_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
    PYINSTANCEOBJECT_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_GC_MALLOC_ALLOC,
    PY_FLAG_GC_DEALLOCATING,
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
    define_global_ptr_null,
    unsigned_div_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    atomic_load_i32,
    cstr,
    define_global_i32,
    define_global_i64,
    define_thread_local_i32,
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
    is_tagged_int,
    untag_int,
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
    untag_int,
)

# Number of classes that ever had ``__del__`` installed (class body or a later
# ``cls.__del__ = f``).  Never decremented: a stale nonzero count only costs
# the lookup.  ``py_user_del_dispatch`` skips its per-dealloc MRO walk while
# this is zero -- the common program, and every pcc1 compile.
define_global_i32("pcc_class_del_defined_count", 0)
define_global_i64("pcc_object_new_cache_mutex_bits", 0)
# abc: an ABCMeta-managed class (``metaclass=ABCMeta``, or any class deriving
# from a managed one such as abc.ABC) computes ``__abstractmethods__`` when
# its class statement creates it (py_class_init_abc). A class whose set is
# non-empty is abstract and object.__new__ (py_instance_new) refuses it. Bits
# 26 and 28 are function and exception roles elsewhere and free on classes.
# Defined before every use, so each use reads a typed integer.
_ABC_MANAGED_CLASS_FLAG = 67108864
_ABSTRACT_CLASS_FLAG = 268435456
# A function's attribute dict, where py_obj_setattr keeps
# ``__isabstractmethod__``.
_FUNC_ATTRS_OFFSET = 88
# The two abc classes are immortal. Publish only after initialization.
define_global_i64("pcc_abc_class_bits", 0)
define_global_i64("pcc_abc_metaclass_bits", 0)
# object's members (CPython vars(object)): built once, scheduler-rooted.
define_global_ptr_null("pcc_object_namespace")
define_global_i32("pcc_object_namespace_registered", 0)
define_global_i64("pcc_object_namespace_mutex_bits", 0)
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
define_global_i32("pcc_builtin_namespaces_registered", 0)
define_global_i32("pcc_class_construct_owned_frame_map", 5)
define_global_i32("pcc_class_construct_borrowed_frame_map", -2)
# Every finished class, oldest first, for type.__subclasses__. The entries are
# addresses, not owners: py_class_dealloc takes a class out before its memory
# goes. The graph lock guards the array, its count and its capacity.
define_global_ptr_null("pcc_class_list")
define_global_i64("pcc_class_list_count", 0)
define_global_i64("pcc_class_list_capacity", 0)


py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_exception_new_args = extern("py_exception_new_args", (c_ptr, c_ptr), c_ptr)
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
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_builtin_kind = extern("pcc_capi_builtin_kind", (c_ptr,), c_int64)
pcc_capi_builtin_value = extern("pcc_capi_builtin_value", (c_ptr,), c_ptr)
py_obj_getattr_with_default = extern("py_obj_getattr_with_default", (c_ptr, c_ptr, c_ptr), c_ptr)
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
py_call_validate_kwargs = extern("py_call_validate_kwargs", (c_ptr,), c_int64)
py_dict_subclass_getattr = extern("py_dict_subclass_getattr", (c_ptr, c_ptr), c_ptr)
py_func_call_bound_forward = extern("py_func_call_bound_forward", (c_ptr, c_ptr), c_ptr)
py_dict_view_new = extern("py_dict_view_new", (c_ptr, c_int64), c_ptr)
py_func_new_bound = extern(
    "py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_mark_class_namespace = extern("py_dict_mark_class_namespace", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_frame_top = extern("py_frame_top", (), c_ptr)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)
pcc_dict_get_name_bytes = extern("pcc_dict_get_name_bytes", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_items = extern("py_dict_items", (c_ptr,), c_ptr)
py_dict_storage_slots = extern("py_dict_storage_slots", (c_ptr, c_ptr), c_int64)
py_dict_get_default_slots = extern("py_dict_get_default_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_dict_update_object = extern("py_dict_update_object", (c_ptr, c_ptr), c_int64)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_tuple_from_splat = extern("py_tuple_from_splat", (c_ptr,), c_ptr)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int32)
py_subs_alloc_user_tag = extern("py_subs_alloc_user_tag", (), c_int32)
py_subs_object_root = extern("py_subs_object_root", (), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_capi_value_descr_get = extern("pcc_capi_value_descr_get", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_value_descr_set = extern("pcc_capi_value_descr_set", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_value_is_data_descriptor = extern("pcc_capi_value_is_data_descriptor", (c_ptr,), c_int64)
pcc_capi_type_from_namespace = extern("pcc_capi_type_from_namespace", (c_ptr, c_ptr, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_tailmatch_range = extern(
    "py_str_tailmatch_range", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64
)
py_str_count_range = extern("py_str_count_range", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_str_find_range = extern("py_str_find_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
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
py_list_setitem = extern("py_list_setitem", (c_ptr, c_int64, c_ptr), c_int64)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
pcc_gc_note_object_freeing = extern(
    "pcc_gc_note_object_freeing", (c_ptr,), c_void
)
# pcc_gc_free_watch_begin's record (layout owned by py_gc_backend.py).
GC_FREE_WATCH_BYTES = 24
py_user_del_dispatch = extern("py_user_del_dispatch", (c_ptr,), c_void)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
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
py_class_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_ptr, c_int64), c_void)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_exc_builtin_class_if_made = extern("py_exc_builtin_class_if_made", (c_int64,), c_ptr)
py_exc_has_member = extern("py_exc_has_member", (c_ptr, c_ptr), c_int64)
py_exc_init = extern("py_exc_init", (c_ptr, c_int64, c_ptr, c_ptr), c_int64)
py_exc_layout_count = extern("py_exc_layout_count", (c_ptr,), c_int64)
py_exc_family_str = extern("py_exc_family_str", (c_ptr, c_int64), c_ptr)
py_exc_state_attr = extern("py_exc_state_attr", (c_ptr, c_ptr), c_ptr)
py_exc_dict = extern("py_exc_dict", (c_ptr, c_int64), c_ptr)
py_exc_state_setattr = extern("py_exc_state_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr_if_empty = extern(
    "pcc_gc_store_field_ptr_if_empty", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_note_relocation_read = extern("pcc_gc_note_relocation_read", (c_ptr,), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_publish_initialized = extern(
    "pcc_gc_publish_initialized", (c_ptr,), c_void
)
pcc_gc_pointer_register = extern(
    "pcc_gc_pointer_register", (c_ptr,), c_int64
)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_container_lock_drain = extern("pcc_container_lock_drain", (), c_void)
pcc_container_lock_pair = extern("pcc_container_lock_pair", (c_ptr, c_ptr), c_void)
pcc_container_unlock_pair = extern("pcc_container_unlock_pair", (c_ptr, c_ptr), c_void)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_thread_world_stop_epoch_held = extern("pcc_thread_world_stop_epoch_held", (), c_int64)
pcc_gc_backend4_zpage_unregister_owner_payload_span = extern(
    "pcc_gc_backend4_zpage_unregister_owner_payload_span",
    (c_ptr, c_ptr),
    c_int64,
)
pcc_gc_backend4_zpage_retarget_owner_payload_span = extern(
    "pcc_gc_backend4_zpage_retarget_owner_payload_span",
    (c_ptr, c_ptr, c_ptr, c_int64),
    c_int64,
)


# Helpers below take only ptrs / cstrs (no int args). They can be
# called from i32-param functions because pcc-Python doesn't need to
# sext anything at the call boundary.


def _class_require_result(result, helper_name, message):
    if ptr_is_null(result) != 0:
        py_runtime_error_if_unset(helper_name, message)
    return result


def _alloc_user_tag() -> int:
    # The substrate owns the shared counter, reserved tags and exhaustion.
    return py_subs_alloc_user_tag()


def _object_root():
    # The substrate owns the canonical root's identity, flags and lifetime.
    return py_subs_object_root()


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(o) -> bool:
    return pcc_gc_pointer_is_managed(o) != 0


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


def _ptr_is_class(o) -> bool:
    o = o
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS


def _note_class_defines_del() -> None:
    n: int = load_i32(global_addr("pcc_class_del_defined_count"), 0)
    store_i32(global_addr("pcc_class_del_defined_count"), 0, n + 1)


# PYCLASSOBJECT_STORE_HOOKS_OFFSET says what may come between ``self.x`` and
# the slot of field ``x``. _STORES_MAY_HOOK: a class in the MRO defines
# ``__setattr__`` or ``__delattr__``. _FIELD_MAY_BE_DESCRIPTOR: one of them
# holds a data descriptor, such as a property, under the name of a field.
# _HAS_DATA_DESCRIPTOR: one holds some data descriptor, so a subclass looks for
# the names of its new fields. _HAS_SUBCLASS: the class is a base. The bits
# from 16 up belong to py_match_runtime.py.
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
_LATE_STORE_HOOKS_SHIFT = 8
define_global_i32("pcc_class_store_hooks", 0)


def _note_class_store_hook(cls, name, describes: int) -> None:
    """``cls.name`` is about to be written; ``describes`` is 1 for a data
    descriptor."""
    flags: int = 0
    if _strs_eq(name, cstr("__setattr__")) != 0 or _strs_eq(name, cstr("__delattr__")) != 0:
        flags = _STORES_MAY_HOOK
    elif describes != 0:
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


def _class_dict_base(cls):
    """The builtin dict type of a dict subclass, NULL for any other class."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) == 0:
        return null()
    return global_load_ptr("pcc_type_cls_dict")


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


def _exception_answers(m, name) -> int:
    """Whether MRO entry ``m`` is a builtin exception class with ``name``."""
    if ptr_is_null(m) != 0 or (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return 0
    index: int = _builtin_namespace_index(m)
    if _exception_namespace_tag(index) < 0:
        return 0
    return _names_contain(_builtin_namespace_names(index), name)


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
        if ptr_is_null(m) == 0 and container != 0 and _container_namespace_index(m) >= 0:
            member = _builtin_namespace_get(_container_namespace_index(m), name)
            if ptr_is_null(member) == 0:
                # The published namespace keeps its members alive.
                py_decref(member)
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
                            method_slot = ptr_add(
                                methods, m_off + PYCLASSMETHOD_FUNC_OFFSET
                            )
                            func = load_ptr(method_slot, 0)
                            store_ptr(method_slot, 0, func)
                            return func
                j = j + 1
        i = i + 1
    return null()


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


def _class_attr_cache_epoch() -> int:
    return atomic_load_i32(
        global_addr("py_class_attr_cache_epoch"), 0, "acquire"
    )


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
    py_gc_track(descriptor)
    if ptr_is_null(load_ptr(doc_slot, 0)) != 0 and ptr_is_null(fget) == 0 and ptr_eq(fget, none_obj) == 0:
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
                pcc_gc_store_ptr(descriptor, doc_slot, found)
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


def _property_copy_accessor(old, offset: int, accessor, replaced: int):
    """The accessor a copy of ``old`` has at ``offset`` (borrowed): the new
    ``accessor`` at the ``replaced`` offset unless it is None, else the one
    ``old`` has, which is written once, before the property is shared."""
    if offset == replaced and ptr_is_null(accessor) == 0 and ptr_eq(accessor, global_load_ptr("py_None")) == 0:
        return accessor
    return pcc_gc_load_ptr(old, ptr_add(old, offset))


def _property_copy(old, accessor, replaced: int):
    """``old.getter(accessor)``, ``.setter`` or ``.deleter``, NEW: a property
    with the accessor at offset ``replaced`` exchanged.

    The copy of a property that took its getter's doc takes the doc of its
    own getter; any other keeps the doc ``old`` has now.
    """
    fget = _property_copy_accessor(old, PYPROPERTYOBJECT_FGET_OFFSET, accessor, replaced)
    fset = _property_copy_accessor(old, PYPROPERTYOBJECT_FSET_OFFSET, accessor, replaced)
    fdel = _property_copy_accessor(old, PYPROPERTYOBJECT_FDEL_OFFSET, accessor, replaced)
    doc = null()
    if (load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_PROPERTY_GETTER_DOC) == 0 or ptr_is_null(fget) != 0:
        doc = py_property_doc(old)
        if ptr_is_null(doc) != 0:
            return null()
    copied = py_property_new_doc(fget, fset, fdel, doc)
    if ptr_is_null(doc) == 0:
        py_decref(doc)
    return copied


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


@c_abi_export("py_instance_bind_method")
def py_instance_bind_method(method, self_obj, name):
    if ptr_is_null(method) != 0 or ptr_is_null(self_obj) != 0:
        return null()
    # ``method`` may also be a native code address.
    if _ptr_can_have_header(method) and load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return py_instance_bind_object(method, self_obj, name)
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


def _function_binds_instance(fn) -> int:
    """Whether a verified PY_TYPE_FUNC acts as a function descriptor.

    Methods already own their receiver. Builtin and extension functions
    have no function descriptor either. An unbound native descriptor such
    as dict.get has none of these markers and still needs its receiver.
    """
    if (load_i32(fn, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_FUNC_BUILTIN) != 0:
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
#   +0 class  +8 epoch  +12 kind  +16 payload  +24 name bytes (NUL-terminated)
define_thread_local_ptr_null("py_attr_resolution_table")
_ATTR_RES_ENTRIES = 16384
_ATTR_RES_ENTRY_SIZE = 64
_ATTR_RES_NAME_MAX = 39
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
# class dict, so it is cached only where methods are (non-moving collectors).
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


def _attr_res_slot(table, cls, name):
    # Pooled C-string names are packed byte by byte ("kind\0width\0"), so
    # every address bit of the name selects the slot: dropping its low bits
    # put a class's neighbouring names into one slot, where they evicted each
    # other on every alternating read.
    slot: int = (
        (ptr_to_int(cls) >> 4) ^ ptr_to_int(name)
    ) & (_ATTR_RES_ENTRIES - 1)
    return ptr_add(table, slot * _ATTR_RES_ENTRY_SIZE)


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
    # Eight bytes per test. The entry's word holds the terminator when
    # (a - 0x01..) & ~a & 0x80.. is nonzero; its lowest set bit marks the
    # first NUL, and only the bytes up to that one have to match.
    offset: int = 0
    while offset <= _ATTR_RES_NAME_MAX:
        if ((ptr_to_int(name) + offset) & 4095) > 4088:
            # The word would reach past the name into the next page.
            if _strs_eq(ptr_add(entry, 24), name) == 0:
                return null()
            return entry
        a: i64 = i64(load_i64(entry, 24 + offset))
        b: i64 = i64(load_i64(name, offset))
        ends: i64 = (a - 72340172838076673) & (a ^ -1) & -9187201950435737472
        if ends != 0:
            if ((a ^ b) & (ends ^ (ends - 1))) != 0:
                return null()
            return entry
        if a != b:
            return null()
        offset = offset + 8
    return null()


# `__getattribute__` absence, keyed by the class alone.  Every instance
# attribute read asks this first; answering it from the name-keyed table cost
# a 17-byte name compare per access.  Entry: +0 class  +8 epoch.
define_thread_local_ptr_null("py_attr_no_getattribute_table")
_NO_GETATTRIBUTE_ENTRIES = 1024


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
    i: int = 0
    while i <= length:
        store_i8(entry, 24 + i, load_i8(name, i))
        i = i + 1
    store_i32(entry, 12, kind)


def _attr_res_hold(entry):
    """A new reference to the class attribute a cached record names at +16,
    or NULL when a class write has retired the record since it was found.

    The record borrows the attribute from the class namespace, and another
    carrier may replace it there at any moment. The epoch at +8 is checked
    and the reference taken in one transaction; a writer advances the epoch,
    waits for the transactions under way (_class_attr_drop_displaced) and
    only then releases what it displaced. Each carrier has its own records,
    so carriers rarely meet on a stripe.
    """
    payload = load_ptr(entry, 16)
    if (
        is_tagged_int(payload) != 0
        or ptr_eq(payload, global_addr("py_none_storage")) != 0
        or ptr_eq(payload, global_addr("py_true_storage")) != 0
        or ptr_eq(payload, global_addr("py_false_storage")) != 0
    ):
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


def _class_attr_exchange(cls, name, value, displaced_out) -> int:
    """Bind ``name`` in ``cls``'s own namespace, or delete it for a NULL
    ``value``, and hand the displaced attribute to the caller.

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
    _bump_class_attr_cache_epoch()
    pcc_py_gc_minor_graph_unlock()
    py_decref(key)
    store_ptr(displaced_out, 0, displaced)
    return status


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
    # Methods are cached by address; the forwarding collectors can move them.
    return 1


# Class-only semantic flag. This bit has a distinct meaning on function
# objects; it is outside all collector bits and is read only after a class check.
_STRUCTSEQ_CLASS_FLAG = 8388608


def _class_is_structseq(cls) -> bool:
    return _ptr_is_class(cls) and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _STRUCTSEQ_CLASS_FLAG) != 0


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
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if py_builtin_type_class_tag(owner) == PY_TYPE_BYTES:
            return 1
        index = index + 1
    return 0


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
    if ptr_is_null(_class_lookup_in_mro(cls, cstr("__init__"))) == 0:
        # The usual class: one method-table probe answers for it.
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
    """PY_TYPE_INT or PY_TYPE_FLOAT when ``cls`` is int or float or derives
    from one (bool through int), else 0."""
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    found: int = 0
    index: int = 0
    while found == 0 and index < n_mro:
        tag: int = py_builtin_type_class_tag(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)))
        if tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT:
            found = tag
        index = index + 1
    return found


def _class_payload_bases(cls) -> int:
    """How many of str, tuple, int, float, bytes, dict, list and set
    ``cls``'s MRO holds: each keeps its value or its items in the one
    appended payload owner, so two conflict."""
    if not _ptr_is_class(cls):
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    count: int = 0
    index: int = 0
    while index < n_mro:
        tag: int = py_builtin_type_class_tag(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)))
        if (tag == PY_TYPE_STR or tag == PY_TYPE_TUPLE or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
                or tag == PY_TYPE_BYTES or tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_SET):
            count = count + 1
        index = index + 1
    return count


def _class_reserve_payload(cls) -> None:
    """Give the instances of a new class the payload owner, if py_class_new
    did not see a builtin in its MRO."""
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    if _instance_storage_slot_count(cls) < n_fields + 2:
        store_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, PYINSTANCEOBJECT_SIZE + (n_fields + 2) * C_POINTER_SIZE)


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


def _instance_builtin_payload_slot(inst, cls):
    # The builtin payload follows the pre-existing reserved owner.
    count: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) + 1
    if count < 1:
        count = 1
    if _instance_storage_slot_count(cls) <= count:
        return null()
    return ptr_add(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + count * C_POINTER_SIZE)


pcc_capi_held_value = extern("pcc_capi_held_value", (c_ptr, c_int64), c_ptr)
pcc_capi_held_slot = extern("pcc_capi_held_slot", (c_ptr,), c_ptr)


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
    """Give a copy the immutable value a str, tuple, int, float or bytes
    subclass instance holds. The items of a dict, list or set subclass are
    copied one by one (py_pickle_copy_runtime)."""
    if not _ptr_is_instance(source) or not _ptr_is_instance(destination):
        return
    if (load_i32(load_ptr(source, PYINSTANCEOBJECT_CLS_OFFSET), PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_CLASS_DICT_SUBCLASS | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS)) != 0:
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


def _field_is_base_slot(cls, idx: int) -> int:
    """1 when a base's ``__slots__`` lays out field ``idx`` of ``cls``, whose
    own instances have a ``__dict__``: the slot keeps the value, and the
    dict never shows it. Asked only once an instance's fields moved to its
    dict, or are about to."""
    name = load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE)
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
    """1 for classes whose `__dict__` leaves the fixed fields in place:
    exception subclasses, whose runtime reads `args` and its other payload
    fields from their slots, and classes whose fields are all `__slots__`
    slots, whose values CPython keeps out of the instance `__dict__`."""
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & (_EXCEPTION_SUBCLASS_CLASS_FLAG | _SLOT_FIELDS_CLASS_FLAG)) != 0:
        return 1
    return 0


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


_INSTANCE_LOOKUP_VARS = 3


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
        attrs = py_class_attrs_dict(o, 1)
        if ptr_is_null(attrs) == 0:
            py_incref(attrs)
            return attrs
    if _is_c_object(o) != 0 or pcc_capi_is_type_object_value(o) != 0:
        found = py_obj_getattr(o, cstr("__dict__"))
        if ptr_is_null(found) == 0 or py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
            return found
        py_clear_exception()
    py_raise_owned(py_exc_new(3, cstr("vars() argument must have __dict__ attribute")))
    return null()


pcc_cached_name_key = extern("pcc_cached_name_key", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr),
    c_ptr,
)
py_obj_generic_setattr = extern("py_obj_generic_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_generic_delattr = extern("py_obj_generic_delattr", (c_ptr, c_ptr), c_int64)
py_obj_default_repr = extern("py_obj_default_repr", (c_ptr,), c_ptr)
py_exc_base_str = extern("py_exc_base_str", (c_ptr, c_int64), c_ptr)
py_exc_family_repr = extern("py_exc_family_repr", (c_ptr, c_int64), c_ptr)
py_dict_subclass_storage = extern("py_dict_subclass_storage", (c_ptr, c_int64), c_ptr)
py_dict_subclass_getitem = extern("py_dict_subclass_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_getitem = extern("py_dict_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_get_default = extern("py_dict_get_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_dict_popitem = extern("py_dict_popitem", (c_ptr,), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_obj_getitem = extern("py_obj_getitem", (c_ptr, c_ptr), c_ptr)
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_obj_assign_subscript = extern("py_obj_assign_subscript", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_delete_subscript = extern("py_obj_delete_subscript", (c_ptr, c_ptr), c_int64)
py_obj_identity_hash = extern("py_obj_identity_hash", (c_ptr,), c_int64)
py_obj_getattr_default = extern("py_obj_getattr_default", (c_ptr, c_ptr), c_ptr)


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
        elif ptr_is_null(m) == 0:
            attrs = py_class_attrs_dict(m, 0)
            if ptr_is_null(attrs) == 0:
                found = py_dict_get(attrs, key)
        i = i + 1
    if owned != 0:
        py_decref(key)
    if ptr_is_null(found) == 0 and _strs_eq(name, cstr("__qualname__")) != 0:
        # type.__new__ takes it out of the namespace: _class_qualname reads it
        # for the class itself, and neither a subclass nor an instance has it.
        py_decref(found)
        return null()
    if ptr_eq(found, global_load_ptr("py_None")) != 0 and _strs_eq(name, cstr("__doc__")) != 0:
        return _generated_doc(pcc_gc_load_ptr(cls, ptr_add(mro, (i - 1) * 8)), found)
    return found


py_dataclass_doc = extern("py_dataclass_doc", (c_ptr,), c_ptr)


def _generated_doc(owner, absent):
    """The docstring that a dataclass without one generates when it is first
    read, or ``absent``. ``owner`` keeps the text, as in CPython."""
    doc = py_dataclass_doc(owner)
    if ptr_is_null(doc) != 0:
        return absent if py_err_occurred() == 0 else null()
    py_class_setattr_raw(owner, cstr("__doc__"), doc)
    py_decref(absent)
    return doc


def _descriptor_method(descriptor, name):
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
    return _class_lookup_in_mro(desc_cls, name)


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


def _descriptor_is_data(descriptor) -> bool:
    if _is_extension_value(descriptor):
        return pcc_capi_value_is_data_descriptor(descriptor) != 0
    if ptr_is_null(descriptor) == 0:
        if is_tagged_int(descriptor) == 0:
            if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
                return True
    if ptr_is_null(_descriptor_method(descriptor, cstr("__set__"))) == 0:
        return True
    if ptr_is_null(_descriptor_method(descriptor, cstr("__delete__"))) == 0:
        return True
    return False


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
                # A property calls its getter with exactly the receiver.
                # Reuse the existing proven positional vector entry for an
                # ordinary compiled function, retaining the live getter across
                # arbitrary user code. A decline calls nothing and keeps the
                # original generic callable/argument/exception path below.
                if (py_err_occurred() == 0 and is_tagged_int(fget) == 0
                        and load_i32(fget, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC):
                    handled = stack_alloc(8)
                    py_incref(fget)
                    vector_result = py_func_try_vector_call_method(fget, obj, null(), handled)
                    py_decref(fget)
                    if load_i64(handled, 0) != 0:
                        return _class_require_result(
                            vector_result, cstr("property __get__"),
                            cstr("class callback returned NULL without setting an exception"),
                        )
                args = py_tuple_new(1)
                if ptr_is_null(args) != 0:
                    return _class_require_result(
                        null(),
                        cstr("py_tuple_new"),
                        cstr("class callback argument tuple allocation failed"),
                    )
                py_tuple_set_item(args, 0, obj)
                out = py_obj_call(fget, args, global_load_ptr("py_None"))
                _class_require_result(
                    out,
                    cstr("property __get__"),
                    cstr("class callback returned NULL without setting an exception"),
                )
                py_decref(args)
                return out
    method = _descriptor_method(descriptor, cstr("__get__"))
    if ptr_is_null(method) != 0:
        return null()
    args = py_tuple_new(3)
    if ptr_is_null(args) != 0:
        return _class_require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("class callback argument tuple allocation failed"),
        )
    py_tuple_set_item(args, 0, descriptor)
    py_tuple_set_item(args, 1, obj)
    py_tuple_set_item(args, 2, owner)
    out = py_obj_call(method, args, global_load_ptr("py_None"))
    _class_require_result(
        out,
        cstr("descriptor __get__"),
        cstr("class callback returned NULL without setting an exception"),
    )
    py_decref(args)
    return out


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
                args = py_tuple_new(2)
                if ptr_is_null(args) != 0:
                    _class_require_result(
                        null(),
                        cstr("py_tuple_new"),
                        cstr("class callback argument tuple allocation failed"),
                    )
                    return -1
                py_tuple_set_item(args, 0, obj)
                py_tuple_set_item(args, 1, value)
                out = py_obj_call(fset, args, global_load_ptr("py_None"))
                _class_require_result(
                    out,
                    cstr("property __set__"),
                    cstr("class callback returned NULL without setting an exception"),
                )
                py_decref(args)
                if ptr_is_null(out) != 0:
                    return -1
                py_decref(out)
                return 0
    method = _descriptor_method(descriptor, cstr("__set__"))
    if ptr_is_null(method) != 0:
        py_raise_owned(py_exc_new(6, cstr("__set__")))
        return -1
    args = py_tuple_new(3)
    if ptr_is_null(args) != 0:
        _class_require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("class callback argument tuple allocation failed"),
        )
        return -1
    py_tuple_set_item(args, 0, descriptor)
    py_tuple_set_item(args, 1, obj)
    py_tuple_set_item(args, 2, value)
    out = py_obj_call(method, args, global_load_ptr("py_None"))
    _class_require_result(
        out,
        cstr("descriptor __set__"),
        cstr("class callback returned NULL without setting an exception"),
    )
    py_decref(args)
    if ptr_is_null(out) != 0:
        return -1
    py_decref(out)
    return 0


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
                args = py_tuple_new(1)
                if ptr_is_null(args) != 0:
                    _class_require_result(
                        null(),
                        cstr("py_tuple_new"),
                        cstr("class callback argument tuple allocation failed"),
                    )
                    return -1
                py_tuple_set_item(args, 0, obj)
                out = py_obj_call(fdel, args, global_load_ptr("py_None"))
                _class_require_result(
                    out,
                    cstr("property __delete__"),
                    cstr("class callback returned NULL without setting an exception"),
                )
                py_decref(args)
                if ptr_is_null(out) != 0:
                    return -1
                py_decref(out)
                return 0
    method = _descriptor_method(descriptor, cstr("__delete__"))
    if ptr_is_null(method) != 0:
        py_raise_owned(py_exc_new(6, cstr("__delete__")))
        return -1
    args = py_tuple_new(2)
    if ptr_is_null(args) != 0:
        _class_require_result(
            null(),
            cstr("py_tuple_new"),
            cstr("class callback argument tuple allocation failed"),
        )
        return -1
    py_tuple_set_item(args, 0, descriptor)
    py_tuple_set_item(args, 1, obj)
    out = py_obj_call(method, args, global_load_ptr("py_None"))
    _class_require_result(
        out,
        cstr("descriptor __delete__"),
        cstr("class callback returned NULL without setting an exception"),
    )
    py_decref(args)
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


def _metaclass(cls):
    if not _ptr_is_class(cls):
        return null()
    metaclass = pcc_gc_load_ptr(cls, ptr_add(cls, PYCLASSOBJECT_METACLASS_OFFSET))
    if not _ptr_is_class(metaclass):
        return null()
    return metaclass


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


def _object_new_captures() -> c_ptr:
    return _object_member_captures(cstr("cls"))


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


def _object_member_captures(first) -> c_ptr:
    return _open_signature_captures(first, py_tuple_new(0))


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


pcc_capi_new_checked = extern("pcc_capi_new_checked", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)


def _object_new_c_type(cls, args):
    """``object.__new__(cls, ...)`` for a class laid out by C code."""
    extra_args = py_tuple_get(args, 1)
    kwargs = py_tuple_get(args, 2)
    result = pcc_capi_new_checked(global_addr("PyBaseObject_Type"), cls, extra_args, kwargs)
    py_decref(extra_args)
    py_decref(kwargs)
    return result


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
        py_decref(cls)
        py_raise_owned(py_exc_new(11, cstr("owned object allocator does not implement this builtin class layout")))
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


def _allocator_set_qualname(function, root) -> int:
    """``type.__new__.__qualname__``: the type's name comes first. 0, or -1."""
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
    return status


def _dict_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _container_new(PY_TYPE_DICT, args)


def _list_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _container_new(PY_TYPE_LIST, args)


def _set_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _container_new(PY_TYPE_SET, args)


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


def _is_builtin_exception_class(cls) -> int:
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


def _has_cached_new(owner) -> int:
    """Whether ``owner`` is a builtin class whose ``__new__`` is made when
    something first asks for it: object, type, str, dict, list, set and the
    exceptions."""
    if ptr_eq(owner, global_load_ptr("py_object_root_cache")) != 0:
        return 1
    tag: int = py_builtin_type_class_tag(owner)
    if tag == PY_TYPE_STR or tag == PY_TYPE_CLASS:
        return 1
    if tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_SET:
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
                else:
                    function = py_func_new_bound(_object_new_entry, captures, cstr("__new__"), null())
            py_decref(captures)
            if ptr_is_null(function) == 0:
                if py_err_occurred() == 0 and _allocator_set_qualname(function, root) == 0:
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
                    py_incref(value)
                    return _class_new_return_value(value, key)
                j = j + 1
            if _has_cached_new(owner) != 0:
                py_decref(key)
                return _object_new_cached(owner)
        i = i + 1
    py_decref(key)
    return null()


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
    if not _ptr_is_class(cls) or ptr_is_null(name) != 0:
        return null()
    cls = cls
    if _cstr_is_dunder_dict(name) != 0:
        attrs = py_class_attrs_dict(cls, 1)
        if ptr_is_null(attrs) == 0:
            py_incref(attrs)
        return attrs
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
    if _strs_eq(name, cstr("__new__")) != 0:
        value = _class_new_lookup(cls)
    else:
        value = _class_attr_lookup_in_mro(cls, name)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(value) == 0:
        bound = _classmethod_bind(value, cls)
        if ptr_eq(bound, value) == 0:
            py_decref(value)
            return bound
        descriptor_value = _descriptor_call_get(value, global_load_ptr("py_None"), cls)
        if ptr_is_null(descriptor_value) == 0 or py_err_occurred() != 0:
            py_decref(value)
            return descriptor_value
        return bound
    if ptr_is_null(metaclass) == 0:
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
    method = py_class_lookup(cls, name)
    if ptr_is_null(method) == 0:
        # __name__ and __mro__ are made for each reading; the others belong
        # to the class.
        if _cstr_is_dunder_name(name) == 0 and _cstr_is_dunder_mro(name) == 0:
            py_incref(method)
        return method
    if py_err_occurred() == 0 and py_class_derives_type(cls) != 0:
        # type's own methods come before object's: type.__init__.
        own_member = _type_namespace_get(name)
        if ptr_is_null(own_member) == 0:
            return own_member
    if py_err_occurred() == 0:
        builtin_member = _builtin_mro_member(cls, name, 1)
        if ptr_is_null(builtin_member) == 0:
            return _object_member_value(builtin_member, null(), cls, name)
    if py_err_occurred() == 0 and _object_member_name(name) != 0 and _mro_builtin_defines(cls, name) == 0:
        member = _object_namespace_get(name)
        if ptr_is_null(member) == 0:
            return _object_member_value(member, null(), cls, name)
    if py_err_occurred() == 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        # type.__module__ of a builtin type, whose namespace does not hold it
        # (CPython keeps none in int.__dict__).
        if _strs_eq(name, cstr("__module__")) != 0:
            return _builtin_type_name_part(cls, 1)
    if py_err_occurred() == 0 and _type_method_name(name) != 0:
        # Any other class binds them (its metaclass is type), as no class or
        # metaclass before type defines them.
        type_member = _type_namespace_get(name)
        if ptr_is_null(type_member) == 0:
            type_bound = py_instance_bind_method(type_member, cls, name)
            py_decref(type_member)
            return type_bound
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
    stored: int = _class_attr_exchange(cls, name, value, displaced)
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
    stored: int = _class_attr_exchange(cls, name, value, displaced)
    if stored == 0:
        _class_method_alias_sync(cls, name, value)
    _class_attr_drop_displaced(load_ptr(displaced, 0))
    return stored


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


def _class_method_alias_sync(cls, name, value) -> None:
    """Make ``cls``'s method-table alias of ``name`` follow its namespace entry.

    CPython's type lookup reads only the class ``__dict__``; pcc's method
    tables are borrowed aliases its MRO walks read first (construction,
    dunder dispatch, method calls). After ``Cls.name = value`` (``value`` a
    function) the alias is that function; after deletion or a non-function
    value there is none. A newly assigned function gains an alias under a
    copied name, since table names must outlive the class.
    """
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
    elif function != 0:
        size: int = strlen(name) + 1
        stable = malloc(size)
        if ptr_is_null(stable) == 0:
            memcpy(stable, name, size)
            py_class_add_method(cls, stable, value)


@c_abi_export("py_class_bind_body_attr")
def py_class_bind_body_attr(cls, name, value) -> int:
    """An assignment in a class body: ``name = value`` binds a function as a
    method, like ``def name`` does."""
    return _class_attr_bind(cls, name, value)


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
    elif delete != 0 and (_cstr_is_dunder_name(name) != 0 or _strs_eq(name, cstr("__qualname__")) != 0):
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
    if _class_store_refused(cls, name, 0) != 0:
        return -1
    if _cstr_is_dunder_name(name) != 0 or _strs_eq(name, cstr("__qualname__")) != 0:
        return _class_set_own_name(cls, name, value)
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
    if _class_store_refused(cls, name, 1) != 0:
        return -1
    displaced = stack_alloc(C_POINTER_SIZE)
    rc: int = _class_attr_exchange(cls, name, null(), displaced)
    if rc == 0:
        _class_method_alias_sync(cls, name, null())
        _bump_class_attr_cache_epoch()
        if _strs_eq(name, cstr("__abstractmethods__")) != 0:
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


def _class_solid_base(cls):
    """The class of ``cls``'s MRO that its instance layout comes from: the
    first builtin type, or a class with non-empty ``__slots__`` (CPython's
    solid_base)."""
    root = global_load_ptr("py_object_root_cache")
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        m = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(m, root) == 0 and _mro_entry_is_builtin(m) != 0:
            return m
        if (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
            if load_i32(m, PYCLASSOBJECT_N_FIELDS_OFFSET) > 0:
                return m
        index = index + 1
    return root


def _mro_entry_is_builtin(m) -> int:
    return 1 if (load_i32(m, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0 else 0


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
    n_methods_i32: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    new_n: int = n_methods_i32 + 1
    methods = load_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET)
    new_methods = realloc(methods, new_n * PYCLASSMETHOD_SIZE)
    if ptr_is_null(new_methods) != 0:
        return
    method_off: int = n_methods_i32 * PYCLASSMETHOD_SIZE
    store_ptr(new_methods, method_off + PYCLASSMETHOD_NAME_OFFSET, name)
    store_ptr(new_methods, method_off + PYCLASSMETHOD_FUNC_OFFSET, func)
    store_i32(new_methods, method_off + PYCLASSMETHOD_NAME_HASH_OFFSET, name_hash)
    store_i32(new_methods, method_off + PYCLASSMETHOD_NAME_LENGTH_OFFSET, name_length)
    store_ptr(cls, PYCLASSOBJECT_METHODS_OFFSET, new_methods)
    store_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET, new_n)
    payload_offset: int = -1
    if ptr_is_null(methods) == 0:
        if ptr_eq(methods, new_methods) == 0:
            payload_offset = pcc_gc_backend4_zpage_retarget_owner_payload_span(
                cls,
                methods,
                new_methods,
                new_n * PYCLASSMETHOD_SIZE,
            )
    if payload_offset < 0:
        if ptr_is_null(methods) == 0:
            if ptr_eq(methods, new_methods) == 0:
                pcc_gc_backend4_zpage_unregister_owner_payload_span(cls, methods)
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
    store_ptr(parts, 0, load_ptr(metaclass, PYCLASSOBJECT_NAME_OFFSET))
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


@c_abi_export("py_metaclass_for_bases")
def py_metaclass_for_bases(bases, keywords):
    """The metaclass of a class statement: the most derived of the one its
    header names, else ``type``, and the metaclasses of the tuple ``bases``.

    ``keywords`` is None or the dict of the header's keywords, which loses
    ``metaclass``. A new reference, or NULL with TypeError set. A callable
    that is not a class is taken as it is.
    """
    winner = null()
    if ptr_eq(keywords, global_load_ptr("py_None")) == 0:
        key = py_str_new(cstr("metaclass"), 9)
        if ptr_is_null(key) != 0:
            return null()
        winner = py_dict_get(keywords, key)
        if ptr_is_null(winner) == 0:
            py_dict_del(keywords, key)
        py_decref(key)
    if ptr_is_null(winner) != 0:
        winner = py_builtin_type_for_tag(PY_TYPE_CLASS)
    if not _ptr_is_class(winner):
        return winner
    count: int = py_tuple_len(bases)
    index: int = 0
    while index < count:
        base = py_tuple_get(bases, index)
        other = py_class_metaclass(base)
        py_decref(base)
        if ptr_is_null(other) == 0:
            if _class_mro_holds(winner, other) != 0:
                py_decref(other)
            elif _class_mro_holds(other, winner) != 0:
                py_decref(winner)
                winner = other
            else:
                py_decref(other)
                py_decref(winner)
                py_raise_owned(py_exc_new(3, cstr(
                    "metaclass conflict: the metaclass of a derived class must be a "
                    "(non-strict) subclass of the metaclasses of all its bases")))
                return null()
        index = index + 1
    return winner


@c_abi_export("py_metaclass_prepare")
def py_metaclass_prepare(metaclass, name, bases, keywords):
    """The namespace a class body fills: what ``metaclass.__prepare__(name,
    bases, **keywords)`` returns, or an empty dict, type's own answer.

    ``keywords`` is a dict or None. A new reference, or NULL with an
    exception set.
    """
    if not _ptr_is_class(metaclass) or ptr_is_null(_class_lookup_in_mro(metaclass, cstr("__prepare__"))) != 0:
        return py_dict_new()
    hook = py_obj_getattr(metaclass, cstr("__prepare__"))
    if ptr_is_null(hook) != 0:
        return null()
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
def py_class_metaclass_init(cls, unseen: int) -> int:
    """``type(cls).__init__(cls, name, bases, namespace)`` for a class a
    class statement made, as type.__call__ runs it after ``__new__``.

    Only a metaclass's own ``__init__`` runs; type's only checks its
    arguments. The namespace is a copy of the class's, as type.__new__
    copies the one it was given. 0, or -1 with the hook's exception set.

    ``unseen`` is 1 when the class statement could not know the metaclass,
    which a base of another module or an expression gave it. Its
    ``__prepare__`` and ``__new__`` have not run then, and cannot any more.
    """
    metaclass = py_class_metaclass(cls)
    if ptr_is_null(metaclass) != 0:
        return 0
    if unseen != 0 and _metaclass_hook_was_skipped(cls, metaclass) != 0:
        py_decref(metaclass)
        return -1
    init = py_class_lookup(metaclass, cstr("__init__"))
    py_decref(metaclass)
    if (ptr_is_null(init) != 0 or is_tagged_int(init) != 0
            or load_i32(init, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC):
        if py_err_occurred() != 0:
            return -1
        return 0
    args = py_tuple_new(4)
    if ptr_is_null(args) != 0:
        return -1
    py_tuple_set_item(args, 0, cls)
    shown = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    name = py_str_new(shown, strlen(shown))
    if ptr_is_null(name) != 0:
        py_decref(args)
        return -1
    py_tuple_set_item(args, 1, name)
    py_decref(name)
    bases = py_obj_getattr(cls, cstr("__bases__"))
    if ptr_is_null(bases) != 0:
        py_decref(args)
        return -1
    py_tuple_set_item(args, 2, bases)
    py_decref(bases)
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        py_decref(args)
        return -1
    own = py_obj_getattr(cls, cstr("__dict__"))
    if ptr_is_null(own) == 0:
        py_dict_update(namespace, own)
        py_decref(own)
    if py_err_occurred() != 0:
        py_decref(namespace)
        py_decref(args)
        return -1
    py_tuple_set_item(args, 3, namespace)
    py_decref(namespace)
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
    result = pcc_capi_new_checked(global_addr("PyBaseObject_Type"), cls, empty, null())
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
    n_slots: int = _instance_storage_slot_count(cls)
    size: int = PYINSTANCEOBJECT_SIZE + n_slots * C_POINTER_SIZE
    inst = pcc_gc_alloc(
        size,
        load_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET),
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
    type_tag_alloc: int = load_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET)
    store_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag_alloc)
    store_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET, cls)
    # An instance owns its class, as a CPython object owns its heap type;
    # py_instance_dealloc releases it last.
    py_incref(cls)
    py_gc_track(inst)
    # The freshly allocated instance is already a new reference; keep this as
    # a raw pointer expression so return lowering does not retain it again.
    return ptr_add(inst, 0)


@c_abi_export("py_instance_get_field")
def py_instance_get_field(inst, idx: int):
    # Every static `self.field` read lands here.  With the read barrier off,
    # pcc_gc_load_ptr is a plain load and pcc_gc_note_relocation_read the
    # identity, so this path makes the same checks -- provenance probe
    # included -- without calling them.
    if load_i32(global_addr("pcc_gc_read_barrier_enabled"), 0) == 0:
        if ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0:
            return null()
        if pcc_gc_pointer_is_managed(inst) == 0:
            return null()
        tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
            return null()
        cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
        if ptr_is_null(cls) != 0:
            return null()
        if load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASS:
            return null()
        if idx < 0 or idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):
            return null()
        # _FIELD_MAY_BE_DESCRIPTOR of some class, early or late
        if (load_i32(global_addr("pcc_class_store_hooks"), 0) & 0x404) != 0:
            if (_class_store_flags(cls) & _FIELD_MAY_BE_DESCRIPTOR) != 0:
                return _instance_missing_field_lookup(inst, idx)
        field_out = stack_alloc(C_POINTER_SIZE)
        if _instance_field_load(
            inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, field_out,
        ) != 0:
            return null()
        field = load_ptr(field_out, 0)
        if ptr_is_null(field) != 0:
            return _instance_unbound_field_read(inst, cls, idx)
        return field
    if not _ptr_is_instance(inst):
        return null()
    if idx < 0:
        return null()
    # Validation heals its own local copy. Derive every subsequent slot from
    # the current receiver, rather than the caller's old relocation address.
    inst = inst
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if idx >= n_fields:
        return null()
    # _FIELD_MAY_BE_DESCRIPTOR of some class, early or late
    if (load_i32(global_addr("pcc_class_store_hooks"), 0) & 0x404) != 0:
        if (_class_store_flags(cls) & _FIELD_MAY_BE_DESCRIPTOR) != 0:
            return _instance_missing_field_lookup(inst, idx)
    v_out = stack_alloc(C_POINTER_SIZE)
    if _instance_field_load(
        inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, v_out,
    ) != 0:
        return null()
    v = load_ptr(v_out, 0)
    if ptr_is_null(v) != 0:
        return _instance_unbound_field_read(inst, cls, idx)
    return v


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


@c_abi_export("py_obj_set_declared_field")
def py_obj_set_declared_field(obj, name, value) -> int:
    """`obj.name = value` for any object, as py_obj_get_declared_field reads
    it. A negative result raised an error or found no such attribute."""
    offset: int = _field_site_offset(obj, name)
    if offset != 0:
        cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
        if _class_may_hook_stores(cls) == 0 and ptr_is_null(_instance_fields_dict(obj, cls)) != 0:
            pcc_gc_store_field_ptr(obj, ptr_add(obj, offset & -2), value)
            return 0
        return py_obj_setattr(obj, name, value)
    _field_site_record(obj, name)
    return py_obj_setattr(obj, name, value)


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
    (0), default (1), custom __getattribute__ (2), and vars (3).  The vars
    route selects a canonical module namespace after input admission; other
    instances retain the existing fixed-field snapshot path.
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
            module_cls = pcc_gc_load_ptr(
                null(), global_addr("pcc_runtime_module_class_cache"),
            )
            if ptr_is_null(module_cls) == 0 and ptr_eq(cls, module_cls) != 0:
                result = py_obj_getattr(pcc_gc_load_ptr(null(), roots), name)
            else:
                result = py_instance_vars(pcc_gc_load_ptr(null(), roots))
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
    if not _ptr_is_instance(inst):
        return 0
    if idx < 0:
        return 0
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):
        return 0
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
    if not _ptr_is_instance(inst):
        return null()
    if ptr_is_null(name) != 0:
        return null()
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if _instance_exc_member(cls, name) != 0:
        return py_exc_state_attr(inst, name)
    return _instance_getattr_default(inst, cls, name)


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
        if custom_lookup != 0:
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
        method = _descriptor_method(descriptor, cstr("__get__"))
        if ptr_is_null(method) != 0:
            return null()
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


def _instance_getattr_default_body(inst, cls, name, slots, owned, out_self):
    """`py_instance_getattr_default` for an instance the caller validated,
    with its class `cls` and a non-NULL `name`."""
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
                    return _instance_missing_field_lookup(inst, empty_index, 1)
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
                return _instance_missing_field_lookup(inst, load_i64(entry, 16), 1)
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
                    return null()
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
                    return null()
    outcome_epoch: int = _class_attr_cache_epoch()
    if _cstr_is_dunder_class(name) != 0:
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
                return null()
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
            return null()
        if field_fallback_rooted != 0:
            # The temporary frame owns the lookup reference until cleanup.
            py_incref(class_attr)
        return class_attr
    if ptr_is_null(cls) != 0:
        return null()
    method = _instance_lookup_hold(slots, owned, 4, _class_lookup_in_mro(cls, name), 1)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(method) == 0:
        # Method tables may hold raw entry points; only function objects are
        # recorded, so a cached method is always safe to call directly.
        if _ptr_can_have_header(method) and load_i32(
            method, PYOBJECTHEADER_TYPE_TAG_OFFSET
        ) == PY_TYPE_FUNC:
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
        return py_instance_bind_method(method, inst, name)
    # dict-subclass inherited method fallback (get / keys / values / items /
    # pop / setdefault / clear). User methods/attrs above win; this only fires
    # for names the user class did not define (PY_FLAG_CLASS_DICT_SUBCLASS).
    # Returns a bound native callable, or NULL -> fall through to __getattr__
    # / AttributeError.
    ds_flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (ds_flags & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        dm = py_dict_subclass_getattr(inst, name)
        if ptr_is_null(dm) == 0:
            return dm
        if py_err_occurred() != 0:
            return null()
    if (ds_flags & 16777216) != 0:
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
    getattr_method = _instance_lookup_hold(
        slots, owned, 4, _class_lookup_in_mro(cls, cstr("__getattr__")), 1,
    )
    if py_err_occurred() != 0:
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
        return _instance_getattr_default(inst, cls, name)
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
        return _instance_getattr_default_body(inst, cls, name, null(), null(), out_self)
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
    return _instance_getattr_default_body(inst, cls, name, null(), null(), out_self)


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
    if is_dict == 0 or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & _EXCEPTION_SUBCLASS_CLASS_FLAG) != 0:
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
py_cleanup_one_root_preserving_exception = extern(
    "py_cleanup_one_root_preserving_exception", (c_ptr,), c_void,
)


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


def _same_instance_layout(old, new) -> int:
    # GC traversal and deallocation derive their bounds from the current
    # class. Compare the complete physical layout before changing any owner.
    count: int = load_i32(old, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if (count < 0 or count != load_i32(new, PYCLASSOBJECT_N_FIELDS_OFFSET)
            or load_i32(old, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET) != load_i32(new, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET)
            or _instance_storage_slot_count(old) != count + 1):
        return 0
    difference: int = load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET) ^ load_i32(new, PYOBJECTHEADER_FLAGS_OFFSET)
    if (difference & (PY_FLAG_CLASS_SLOTS_ONLY | _SLOT_FIELDS_CLASS_FLAG)) != 0:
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
    if (ptr_is_null(old) != 0 or _mutable_instance_class(old) == 0
            or _mutable_instance_class(load_ptr(inputs, C_POINTER_SIZE)) == 0):
        py_raise_owned(py_exc_new(3, cstr(
            "__class__ assignment only supported for mutable types or ModuleType subclasses")))
        return -1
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
        if ptr_is_null(class_attr) != 0:
            # No class attribute at all, so no data descriptor: the same
            # outcome the read path records for this field.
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
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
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


def _object_member_arity(receiver, name, kind: int, expected: int, given: int,
                         keywords: int) -> int:
    return _member_arity(cstr("object"), receiver, name, kind, expected, given, keywords)


def _object_call_args(args, slots) -> None:
    """slots[0..2] = self, the extra positional tuple, the keyword dict (owned)."""
    store_ptr(slots, 0, py_tuple_get(args, 0))
    store_ptr(slots, C_POINTER_SIZE, py_tuple_get(args, 1))
    store_ptr(slots, 2 * C_POINTER_SIZE, py_tuple_get(args, 2))


def _object_call_release(slots) -> None:
    index: int = 0
    while index < 3:
        value = load_ptr(slots, index * C_POINTER_SIZE)
        if ptr_is_null(value) == 0:
            py_decref(value)
        index = index + 1


def _object_call_check(slots, name, kind: int, expected: int) -> int:
    return _member_call_check(slots, cstr("object"), name, kind, expected)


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
    has ``expected`` arguments (-1: any number); else -1 with a TypeError."""
    _object_call_args(args, slots)
    if expected < 0:
        expected = _member_call_given(slots)
    return _member_call_check(slots, owner, name, kind, expected)


@c_abi_export("py_builtin_member_end")
def py_builtin_member_end(slots: c_ptr) -> None:
    _object_call_release(slots)


@c_abi_export("py_builtin_member_receiver_error")
def py_builtin_member_receiver_error(kind: int, owner: c_ptr, name: c_ptr, receiver: c_ptr) -> None:
    _member_receiver_error(kind, owner, name, receiver)


def _object_new_ref(value):
    py_incref(value)
    return value


def _object_receiver_class(receiver):
    if _ptr_is_instance(receiver):
        return pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
    return null()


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


def _type_method_name(name) -> int:
    """Whether ``name`` is a method of type that every class reads bound."""
    return _names_contain(cstr(" __instancecheck__ __subclasscheck__ __subclasses__ mro "), name)


def _type_namespace_get(name):
    """A NEW member of builtin type's namespace, or NULL: ``__call__``,
    ``__init__``, ``__setattr__`` and ``__delattr__``, which super() reaches
    from a metaclass, and the methods every class also reads as an attribute
    (_type_method_name)."""
    is_call: int = _strs_eq(name, cstr("__call__"))
    is_store: int = _strs_eq(name, cstr("__setattr__"))
    is_delete: int = _strs_eq(name, cstr("__delattr__"))
    is_init: int = _strs_eq(name, cstr("__init__"))
    if is_call + is_store + is_delete + is_init == 0 and _type_method_name(name) == 0:
        return null()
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


def _property_own_name(descriptor):
    """A NEW str: the name of a property's getter, or NULL."""
    getter = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET))
    if ptr_is_null(getter) != 0:
        return null()
    name = py_obj_getattr(getter, cstr("__name__"))
    if ptr_is_null(name) != 0:
        py_clear_exception()
    elif _object_is_str(name) == 0:
        py_decref(name)
        return null()
    return name


def _descriptor_get_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # descriptor.__get__(instance, owner=None) of a builtin descriptor.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    given: int = _member_call_given(slots)
    none = global_load_ptr("py_None")
    if given == 0 or given > 2 or _member_call_keywords(slots) != 0:
        if _member_call_keywords(slots) != 0:
            py_raise_owned(py_exc_new(3, cstr("wrapper __get__() takes no keyword arguments")))
        elif given == 0:
            py_raise_owned(py_exc_new(3, cstr("__get__ expected at least 1 argument, got 0")))
        else:
            decimal = stack_alloc(24)
            _member_decimal(decimal, given)
            parts = stack_alloc(2 * C_POINTER_SIZE)
            store_ptr(parts, 0, cstr("__get__ expected at most 2 arguments, got "))
            store_ptr(parts, C_POINTER_SIZE, decimal)
            _super_raise_message(3, parts, 2)
    else:
        instance = _object_call_arg(slots, 0)
        owner = _object_call_arg(slots, 1) if given == 2 else _object_new_ref(none)
        if ptr_eq(owner, none) != 0:
            if ptr_eq(instance, none) != 0:
                py_raise_owned(py_exc_new(3, cstr("__get__(None, None) is invalid")))
            else:
                py_decref(owner)
                owner = py_type_builtin(instance)
        if py_err_occurred() == 0:
            result = _descriptor_call_get(load_ptr(slots, 0), instance, owner)
        py_decref(owner)
        py_decref(instance)
    _object_call_release(slots)
    return result


def _property_store_entry(args: c_ptr, operation, count: int) -> c_ptr:
    # property.__set__(instance, value) and property.__delete__(instance).
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _member_call_check(slots, cstr("property"), operation, 0, count) == 0:
        descriptor = load_ptr(slots, 0)
        instance = _object_call_arg(slots, 0)
        status: int = 0
        if count == 2:
            value = _object_call_arg(slots, 1)
            status = _descriptor_call_set(descriptor, instance, value)
            py_decref(value)
        else:
            status = _descriptor_call_delete(descriptor, instance)
        if status == 0:
            result = _object_new_ref(global_load_ptr("py_None"))
        py_decref(instance)
    _object_call_release(slots)
    return result


def _property_set_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _property_store_entry(args, cstr("__set__"), 2)


def _property_delete_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _property_store_entry(args, cstr("__delete__"), 1)


def _property_copy_entry(args: c_ptr, operation, replaced: int) -> c_ptr:
    # property.getter(fget), property.setter(fset) and property.deleter(fdel).
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _member_call_check(slots, cstr("property"), operation, 1, 1) == 0:
        accessor = _object_call_arg(slots, 0)
        result = _property_copy(load_ptr(slots, 0), accessor, replaced)
        py_decref(accessor)
    _object_call_release(slots)
    return result


def _property_getter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _property_copy_entry(args, cstr("getter"), PYPROPERTYOBJECT_FGET_OFFSET)


def _property_setter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _property_copy_entry(args, cstr("setter"), PYPROPERTYOBJECT_FSET_OFFSET)


def _property_deleter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _property_copy_entry(args, cstr("deleter"), PYPROPERTYOBJECT_FDEL_OFFSET)


@c_abi_export("py_descriptor_protocol_method")
def py_descriptor_protocol_method(descriptor, name):
    """``__get__`` of a property, classmethod or staticmethod object, or a
    property's ``__set__``, ``__delete__``, ``getter``, ``setter`` and
    ``deleter``, bound to ``descriptor``: a new reference, or NULL for any
    other name."""
    is_get: int = _strs_eq(name, cstr("__get__"))
    is_set: int = _strs_eq(name, cstr("__set__"))
    is_delete: int = _strs_eq(name, cstr("__delete__"))
    is_getter: int = _strs_eq(name, cstr("getter"))
    is_setter: int = _strs_eq(name, cstr("setter"))
    is_deleter: int = _strs_eq(name, cstr("deleter"))
    if is_get + is_set + is_delete + is_getter + is_setter + is_deleter == 0:
        return null()
    if is_get == 0 and load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_PROPERTY:
        return null()
    captures = _object_member_captures(cstr("self"))
    if ptr_is_null(captures) != 0:
        return null()
    function = null()
    if is_get != 0:
        function = py_func_new_bound(_descriptor_get_entry, captures, cstr("__get__"), null())
    elif is_set != 0:
        function = py_func_new_bound(_property_set_entry, captures, cstr("__set__"), null())
    elif is_delete != 0:
        function = py_func_new_bound(_property_delete_entry, captures, cstr("__delete__"), null())
    elif is_getter != 0:
        function = py_func_new_bound(_property_getter_entry, captures, cstr("getter"), null())
    elif is_setter != 0:
        function = py_func_new_bound(_property_setter_entry, captures, cstr("setter"), null())
    else:
        function = py_func_new_bound(_property_deleter_entry, captures, cstr("deleter"), null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return null()
    bound = py_instance_bind_method(function, descriptor, name)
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
        result = py_int_from_i64(py_obj_identity_hash(load_ptr(slots, 0)))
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
            _object_typed_error(cstr("__format__() argument must be str, not "), spec, cstr(""))
        elif py_str_byte_len(spec) != 0:
            py_raise_type_named_error(cstr("unsupported format string passed to "),
                                      load_ptr(slots, 0), cstr(".__format__"))
        else:
            result = py_obj_str(load_ptr(slots, 0))
        if ptr_is_null(spec) == 0:
            py_decref(spec)
    _object_call_release(slots)
    return result


PyObject_GenericSetAttr = extern("PyObject_GenericSetAttr", (c_ptr, c_ptr, c_ptr), c_int32)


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


def _object_missing_attribute(receiver, text, tail):
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("'"))
    store_ptr(parts, C_POINTER_SIZE, _object_type_name(receiver))
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' object has no attribute '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, text)
    store_ptr(parts, 4 * C_POINTER_SIZE, tail)
    return _super_raise_message(6, parts, 5)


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


def _object_sizeof_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # pcc's own instance layout size, as each implementation reports its own.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__sizeof__"), 1, 0) == 0:
        size: int = PYINSTANCEOBJECT_SIZE
        cls = _object_receiver_class(load_ptr(slots, 0))
        if ptr_is_null(cls) == 0:
            size = load_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET)
        result = py_int_from_i64(size)
    _object_call_release(slots)
    return result


def _reduction_call(name, slots, count: int) -> c_ptr:
    """NEW result of ``name`` in the _pcc_reduce module with the first
    ``count`` objects of ``slots``. NULL without an exception when the program
    does not hold the module."""
    module = py_compiled_module_import_by_name(cstr("_pcc_reduce"))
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


def _object_getstate_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # object_getstate_default: the instance dict, None for an empty or missing
    # one; with bound __slots__ a pair of that and the dict of the slots.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _object_call_check(slots, cstr("__getstate__"), 1, 0) == 0:
        receiver = load_ptr(slots, 0)
        cls = _object_receiver_class(receiver)
        if ptr_is_null(cls) == 0 and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) != 0:
            result = _object_new_ref(global_load_ptr("py_None"))
        else:
            result = py_obj_vars(receiver)
            if ptr_is_null(result) == 0 and py_dict_len(result) == 0:
                py_decref(result)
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
            _object_type_error(cstr("cannot pickle '"), load_ptr(pcc_capi_cext_type_for_object(receiver), 32),
                               cstr("' object"))
        elif overridden == 0:
            result = _object_reduction(args, slots, _object_call_arg(slots, 0), cstr("object.__reduce_ex__()"))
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


def _object_namespace():
    """object's namespace, borrowed from its scheduler root, or NULL with an exception."""
    published = pcc_gc_load_ptr(null(), global_addr("pcc_object_namespace"))
    if ptr_is_null(published) == 0:
        return published
    mutex = _object_namespace_mutex()
    if ptr_is_null(mutex) != 0 or pcc_mutex_lock(mutex) != 0:
        return _class_require_result(null(), cstr("object namespace"),
                                     cstr("object namespace lock failed"))
    published = pcc_gc_load_ptr(null(), global_addr("pcc_object_namespace"))
    if ptr_is_null(published) == 0:
        pcc_mutex_unlock(mutex)
        return published
    if load_i32(global_addr("pcc_object_namespace_registered"), 0) == 0:
        handle = pcc_gc_scheduler_root_register_handle(global_addr("pcc_object_namespace"))
        if ptr_is_null(handle) != 0:
            pcc_mutex_unlock(mutex)
            return _class_require_result(null(), cstr("object namespace"),
                                         cstr("object namespace root registration failed"))
        store_i32(global_addr("pcc_object_namespace_registered"), 0, 1)
    namespace = _object_namespace_build()
    if ptr_is_null(namespace) != 0:
        pcc_mutex_unlock(mutex)
        return null()
    pcc_py_gc_minor_graph_lock()
    pcc_gc_store_root(global_addr("pcc_object_namespace"), namespace)
    pcc_py_gc_minor_graph_unlock()
    py_decref(namespace)
    pcc_mutex_unlock(mutex)
    return pcc_gc_load_ptr(null(), global_addr("pcc_object_namespace"))


def _object_member_name(name) -> int:
    """Whether ``name`` is a key of object's namespace, without allocating.

    Every member is a dunder, so other names cost two byte loads; the
    attribute-miss paths ask this before any namespace or MRO work.
    """
    if load_i8(name, 0) != 95 or load_i8(name, 1) != 95:
        return 0
    return _names_contain(cstr(' __delattr__ __dir__ __doc__ __eq__ __format__ __ge__ __getattribute__ __getstate__ __gt__ __hash__ __init__ __init_subclass__ __le__ __lt__ __ne__ __new__ __reduce__ __reduce_ex__ __repr__ __setattr__ __sizeof__ __str__ __subclasshook__ '), name)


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
    """CPython 3.15 vars(T) for the builtin types pcc keeps in MROs."""
    if tag == PY_TYPE_STR:
        return cstr(' __add__ __contains__ __doc__ __eq__ __format__ __ge__ __getitem__ __getnewargs__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __mod__ __mul__ __ne__ __new__ __repr__ __rmod__ __rmul__ __sizeof__ __str__ capitalize casefold center count encode endswith expandtabs find format format_map index isalnum isalpha isascii isdecimal isdigit isidentifier islower isnumeric isprintable isspace istitle isupper join ljust lower lstrip maketrans partition removeprefix removesuffix replace rfind rindex rjust rpartition rsplit rstrip split splitlines startswith strip swapcase title translate upper zfill ')
    if tag == PY_TYPE_TUPLE:
        return cstr(' __add__ __class_getitem__ __contains__ __doc__ __eq__ __ge__ __getitem__ __getnewargs__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __mul__ __ne__ __new__ __repr__ __rmul__ count index ')
    if tag == PY_TYPE_DICT:
        return cstr(' __class_getitem__ __contains__ __delitem__ __doc__ __eq__ __ge__ __getitem__ __gt__ __hash__ __init__ __ior__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __or__ __repr__ __reversed__ __ror__ __setitem__ __sizeof__ clear copy fromkeys get items keys pop popitem setdefault update values ')
    if tag == PY_TYPE_LIST:
        return cstr(' __add__ __class_getitem__ __contains__ __delitem__ __doc__ __eq__ __ge__ __getitem__ __gt__ __hash__ __iadd__ __imul__ __init__ __iter__ __le__ __len__ __lt__ __mul__ __ne__ __new__ __repr__ __reversed__ __rmul__ __setitem__ __sizeof__ append clear copy count extend index insert pop remove reverse sort ')
    if tag == PY_TYPE_SET:
        return cstr(' __and__ __class_getitem__ __contains__ __doc__ __eq__ __ge__ __gt__ __hash__ __iand__ __init__ __ior__ __isub__ __iter__ __ixor__ __le__ __len__ __lt__ __ne__ __new__ __or__ __rand__ __reduce__ __repr__ __ror__ __rsub__ __rxor__ __sizeof__ __sub__ __xor__ add clear copy difference difference_update discard intersection intersection_update isdisjoint issubset issuperset pop remove symmetric_difference symmetric_difference_update union update ')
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



def _builtin_base_names(m):
    """CPython's ``vars(T)`` names when MRO entry ``m`` is a builtin type, else NULL."""
    tag: int = py_builtin_type_class_tag(m)
    if tag == -6:
        # frozenset: set's namespace without the mutators and in-place ops.
        return cstr(' __and__ __class_getitem__ __contains__ __doc__ __eq__ __ge__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __or__ __rand__ __reduce__ __repr__ __ror__ __rsub__ __rxor__ __sizeof__ __sub__ __xor__ copy difference intersection isdisjoint issubset issuperset symmetric_difference union ')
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


def _super_raise_builtin_gap(base_name, name):
    """super() reached a builtin base whose CPython namespace defines ``name``."""
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("super(): attribute '"))
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' of builtin base '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, base_name)
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' is not implemented natively"))
    return _super_raise_message(11, parts, 5)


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


# ---- builtin bases' namespaces ----------------------------------------------
# A builtin base answers attribute lookup and super() from its own CPython
# namespace (vars(T)) at its MRO position. Like object's, these namespaces
# live beside the class objects: internal dispatch (py_obj_str's exception
# branch, the dict-subclass storage hooks) must not take their members for
# user overrides. Index 0 is BaseException, 1 KeyError, 2 dict, 3 list, 4 set;
# 5 to 11 are the exceptions with members of their own
# (_exception_namespace_tag). A name the CPython namespace defines and these
# lack stays an explicit gap.


def _builtin_namespace_names(index: int):
    """The member names of native namespace ``index`` (space-delimited)."""
    if index == 0:
        return cstr(' __init__ __str__ __repr__ add_note with_traceback ')
    if index == 1:
        return cstr(' __str__ ')
    if index == 3:
        return cstr(' __init__ __repr__ __hash__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __iter__ __len__ __getitem__ __setitem__ __delitem__ __add__ __mul__ __rmul__ __contains__ __iadd__ __imul__ __reversed__ append clear copy count extend index insert pop remove reverse sort ')
    if index == 5:
        return cstr(' __init__ __str__ ')
    if index == 6:
        return cstr(' __init__ __str__ __repr__ ')
    if index == 7:
        return cstr(' __init__ ')
    if index == 8:
        return cstr(' __init__ ')
    if index == 9:
        return cstr(' __init__ __str__ ')
    if index == 10:
        return cstr(' __init__ ')
    if index == 11:
        return cstr(' __init__ ')
    if index == 4:
        return cstr(' __init__ __repr__ __hash__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __iter__ __len__ __contains__ __sub__ __rsub__ __and__ __rand__ __xor__ __rxor__ __or__ __ror__ __isub__ __iand__ __ixor__ __ior__ add clear copy discard difference difference_update intersection intersection_update isdisjoint issubset issuperset pop remove symmetric_difference symmetric_difference_update union update ')
    return cstr(' __init__ __getitem__ __setitem__ __delitem__ __contains__ __len__ __iter__ __repr__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __or__ __ror__ __ior__ get keys values items pop popitem setdefault update clear copy ')


def _builtin_namespace_slot(index: int):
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
    return global_addr("pcc_dict_namespace")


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
    return -1


def _builtin_namespace_index(m) -> int:
    """Native namespace of builtin MRO entry ``m``, or -1."""
    if ptr_is_null(m) != 0:
        return -1
    index: int = 0
    while index < 12:
        exception_tag: int = _exception_namespace_tag(index)
        # A class never made is no entry of any MRO.
        if exception_tag >= 0 and ptr_eq(m, py_exc_builtin_class_if_made(exception_tag)) != 0:
            return index
        index = index + 1
    if ptr_eq(m, global_load_ptr("pcc_type_cls_dict")) != 0:
        return 2
    return _container_namespace_index(m)


@c_abi_export("py_class_builtin_definer")
def py_class_builtin_definer(cls, from_class, name) -> int:
    """Who answers ``name`` along the MRO of ``cls``, a subclass of dict or of
    an exception, after ``from_class`` unless that is NULL: -1 for a class of
    the program, the tag of a builtin exception class, 0 for dict."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    if ptr_is_null(from_class) == 0:
        index = _super_mro_index(cls, from_class) + 1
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
    if ptr_is_null(_class_lookup_in_mro(cls, name)) == 0:
        return 1
    attribute = _class_attr_lookup_in_mro(cls, name)
    if ptr_is_null(attribute) != 0:
        return 0
    py_decref(attribute)
    return 1


def _container_namespace_index(m) -> int:
    """3 for the builtin list type object, 4 for set, else -1."""
    if ptr_is_null(m) != 0:
        return -1
    if ptr_eq(m, global_load_ptr("pcc_type_cls_list")) != 0:
        return 3
    if ptr_eq(m, global_load_ptr("pcc_type_cls_set")) != 0:
        return 4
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


def _member_decimal(buf, value: int):
    """``buf`` (24 bytes) holding ``value`` in decimal, NUL-terminated."""
    end: int = _object_decimal_append(buf, 0, value)
    store_i8(buf, end, 0)
    return buf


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


def _member_call_check(slots, owner, name, kind: int, expected: int) -> int:
    return _member_arity(owner, load_ptr(slots, 0), name, kind, expected,
                         _member_call_given(slots), _member_call_keywords(slots))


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
    if _member_tag(receiver) == PY_TYPE_EXC or _ptr_is_instance(receiver):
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
            _object_typed_error(cstr("add_note() argument must be str, not "), note, cstr(""))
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
    storage = _dict_member_storage(load_ptr(slots, 0), 1, name)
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
        result = py_dict_get(storage, key)
        if ptr_is_null(result) == 0:
            py_dict_del(storage, key)
            if py_err_occurred() != 0:
                py_decref(result)
                result = null()
        elif py_err_occurred() == 0:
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
            py_raise_owned(py_exc_new_with_value(4, py_str_new(cstr("popitem(): dictionary is empty"), 29)))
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
        result = _dict_copy_of(_dict_merge_source(load_ptr(slots, 0), storage))
    _object_call_release(slots)
    return result


# ---- construction and lookup ----------------------------------------------------


def _exception_namespace_fill(namespace, index: int, captures) -> int:
    """Add the members of the exceptions with members of their own."""
    if index == 5:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_oserror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_oserror_str_entry, captures, cstr("__str__"), null()), 0))
    if index == 6:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_importerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_importerror_str_entry, captures, cstr("__str__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_importerror_repr_entry, captures, cstr("__repr__"), null()), 0))
    if index == 7:
        return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_attributeerror_init_entry, captures, cstr("__init__"), null()), 0)
    if index == 8:
        return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_nameerror_init_entry, captures, cstr("__init__"), null()), 0)
    if index == 9:
        return (_object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_syntaxerror_init_entry, captures, cstr("__init__"), null()), 0)
                | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_syntaxerror_str_entry, captures, cstr("__str__"), null()), 0))
    if index == 10:
        return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_stopiteration_init_entry, captures, cstr("__init__"), null()), 0)
    return _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_systemexit_init_entry, captures, cstr("__init__"), null()), 0)


def _builtin_namespace_build(index: int):
    """A NEW dict of native namespace ``index``'s members."""
    namespace = py_dict_new()
    if ptr_is_null(namespace) != 0:
        return null()
    # Each entry appears directly in py_func_new_bound so the port compiler
    # passes its code address (a function value through a helper would be
    # boxed as an object).
    captures = _object_member_captures(cstr("self"))
    status: int = 0
    if ptr_is_null(captures) != 0:
        status = -1
    else:
        if index == 0:
            status = status | _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_exception_init_entry, captures, cstr("__init__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_exception_str_entry, captures, cstr("__str__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_exception_repr_entry, captures, cstr("__repr__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("add_note"), py_func_new_bound(_exception_add_note_entry, captures, cstr("add_note"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("with_traceback"), py_func_new_bound(_exception_with_traceback_entry, captures, cstr("with_traceback"), null()), 0)
        elif index == 1:
            status = status | _object_namespace_add(namespace, cstr("__str__"), py_func_new_bound(_keyerror_str_entry, captures, cstr("__str__"), null()), 0)
        elif index == 3 or index == 4:
            status = status | _container_namespace_fill(namespace, index, captures)
        elif _exception_namespace_tag(index) >= 0:
            status = status | _exception_namespace_fill(namespace, index, captures)
        else:
            status = status | _object_namespace_add(namespace, cstr("__init__"), py_func_new_bound(_dict_init_entry, captures, cstr("__init__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__getitem__"), py_func_new_bound(_dict_getitem_entry, captures, cstr("__getitem__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__setitem__"), py_func_new_bound(_dict_setitem_entry, captures, cstr("__setitem__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__delitem__"), py_func_new_bound(_dict_delitem_entry, captures, cstr("__delitem__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__contains__"), py_func_new_bound(_dict_contains_entry, captures, cstr("__contains__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__len__"), py_func_new_bound(_dict_len_entry, captures, cstr("__len__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__iter__"), py_func_new_bound(_dict_iter_entry, captures, cstr("__iter__"), null()), 0)
            status = status | _object_namespace_add(namespace, cstr("__repr__"), py_func_new_bound(_dict_repr_entry, captures, cstr("__repr__"), null()), 0)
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
        py_decref(captures)
    if status != 0:
        py_decref(namespace)
        return _class_require_result(null(), cstr("builtin namespace"),
                                     cstr("builtin namespace construction failed"))
    return namespace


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


def _builtin_namespace_get(index: int, name):
    """Member ``name`` of native namespace ``index`` as a NEW reference, or NULL."""
    if _names_contain(_builtin_namespace_names(index), name) == 0:
        return null()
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
    if ((flags & 16777216) == 0 and include_type == 0) or _names_contain(_builtin_namespace_names(0), name) == 0:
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


# ---- list and set subclasses ---------------------------------------------
# A class deriving from the builtin list or set keeps that type object in its
# MRO (PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS). _class_lookup_in_mro answers
# its entry from the native namespaces built here, so user definitions earlier
# in the MRO win, and super(), the class call's __init__, attribute access and
# every special-method protocol find list's and set's own members. An instance
# keeps its container in the appended payload slot, as a dict subclass keeps
# its items. A member acts on an exact list or set receiver as well; anything
# else gets CPython's descriptor TypeError.


def _container_type_name(tag: int):
    if tag == PY_TYPE_LIST:
        return cstr("list")
    return cstr("set")


def _class_has_container_base(cls, tag: int) -> int:
    """Whether ``cls``'s MRO holds the builtin list (``tag`` LIST) or set."""
    if ptr_is_null(cls) != 0:
        return 0
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS) == 0:
        return 0
    wanted: int = 3 if tag == PY_TYPE_LIST else 4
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
    """The list or set (borrowed) a container subclass instance holds, made
    empty on first use when ``create``; NULL otherwise."""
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
    builtin with ``tag``, created on first use; NULL for anything else."""
    if _ptr_is_instance(value) and _class_has_container_base(_object_receiver_class(value), tag) != 0:
        return _container_storage(value, tag, 1)
    return null()


def _container_like(value, tag: int):
    """``value`` itself when it is an exact list/set (``tag``), the storage of
    a subclass instance, else NULL without an exception."""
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
    if ptr_is_null(storage) == 0 or py_err_occurred() != 0:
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


def _container_compare(storage, other, tag: int, op: int):
    """list/set rich comparison: NotImplemented for another kind of operand."""
    other_storage = _container_like(other, tag)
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
    if py_obj_len(storage) != 0:
        inner = py_obj_repr(storage)
        if ptr_is_null(inner) != 0:
            py_decref(shown)
            return null()
        inner_len = load_i64(inner, PYSTROBJECT_BYTE_LEN_OFFSET)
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
            memcpy(ptr_add(buf, shown_len + 1), py_str_utf8(inner), inner_len)
        store_i8(buf, shown_len + 1 + inner_len, 41)  # )
        store_i8(buf, total, 0)
        result = py_str_new(buf, total)
        free(buf)
    if ptr_is_null(inner) == 0:
        py_decref(inner)
    py_decref(shown)
    return result


def _container_delegate(storage, name, slots):
    """``storage.name(*args, **kwargs)`` through the container's own method."""
    if _strs_eq(name, cstr("sort")) != 0:
        return _list_sort_call_abi(storage, load_ptr(slots, C_POINTER_SIZE),
                                   load_ptr(slots, 2 * C_POINTER_SIZE))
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


def _container_init(storage, tag: int, owner, slots):
    """list.__init__ / set.__init__: clear, then take an optional iterable."""
    if _member_call_keywords(slots) != 0:
        parts = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(parts, 0, owner)
        store_ptr(parts, C_POINTER_SIZE, cstr("() takes no keyword arguments"))
        return _super_raise_message(3, parts, 2)
    given: int = _member_call_given(slots)
    if given > 1:
        parts = stack_alloc(4 * C_POINTER_SIZE)
        store_ptr(parts, 0, owner)
        store_ptr(parts, C_POINTER_SIZE, cstr(" expected at most 1 argument, got "))
        number = stack_alloc(24)
        store_ptr(parts, 2 * C_POINTER_SIZE, _member_decimal(number, given))
        return _super_raise_message(3, parts, 3)
    if tag == PY_TYPE_LIST:
        py_list_clear(storage)
    else:
        py_set_clear(storage)
    if py_err_occurred() != 0:
        return null()
    if given == 1:
        source = _object_call_arg(slots, 0)
        method = py_obj_getattr(storage, cstr("extend") if tag == PY_TYPE_LIST else cstr("update"))
        done = null()
        if ptr_is_null(method) == 0:
            call_args = py_tuple_new(1)
            if ptr_is_null(call_args) == 0:
                py_tuple_set_item(call_args, 0, source)
                done = py_obj_call(method, call_args, null())
                py_decref(call_args)
            py_decref(method)
        py_decref(source)
        if ptr_is_null(done) != 0:
            return null()
        py_decref(done)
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
            or _strs_eq(name, cstr("__repr__")) != 0 or _strs_eq(name, cstr("__reversed__")) != 0):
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
        if tag == PY_TYPE_SET:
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
            result = py_obj_mul(storage, first)
        else:
            # __iadd__ extends with any iterable, __imul__ repeats in place;
            # both answer the receiver itself.
            done = null()
            if _strs_eq(name, cstr("__iadd__")) != 0:
                method = py_obj_getattr(storage, cstr("extend"))
                if ptr_is_null(method) == 0:
                    call_args = py_tuple_new(1)
                    if ptr_is_null(call_args) == 0:
                        py_tuple_set_item(call_args, 0, first)
                        done = py_obj_call(method, call_args, null())
                        py_decref(call_args)
                    py_decref(method)
            else:
                done = py_obj_inplace_op(storage, first, 2)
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


def _container_namespace_fill(namespace, index: int, captures) -> int:
    """list's (``index`` 3) or set's (4) members. Both are unhashable."""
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
    """``cls`` derives from the builtin list or set, which its MRO holds."""
    if ptr_is_null(cls) != 0:
        return
    # Special-method lookup reads these namespaces under the graph lock, where
    # it cannot build them: publish both before any instance exists.
    _builtin_namespace(3)
    _builtin_namespace(4)
    _class_reserve_payload(cls)
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET,
                   PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS, "relaxed")


@c_abi_export("py_builtin_exception_member")
def py_builtin_exception_member(exc, name):
    """``exc.name`` from the builtin exception namespaces along the class of
    a builtin exception object, bound, or NULL with no exception set."""
    if ptr_is_null(exc) != 0 or ptr_is_null(name) != 0 or _member_tag(exc) != PY_TYPE_EXC:
        return null()
    if _names_contain(_builtin_namespace_names(0), name) == 0:
        return null()
    cls = pcc_gc_load_ptr(exc, ptr_add(exc, 16))
    if ptr_is_null(cls) != 0:
        return null()
    member = _builtin_mro_member(cls, name, 1)
    if ptr_is_null(member) != 0:
        return null()
    bound = py_instance_bind_method(member, exc, name)
    py_decref(member)
    return bound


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


pcc_capi_super_start = extern("pcc_capi_super_start", (c_ptr, c_ptr), c_ptr)
pcc_capi_super_getattr = extern("pcc_capi_super_getattr", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)


def _super_c_start(receiver, from_cls):
    """BORROW the C type a super() search starts from, or NULL when only pcc
    classes take part: the class statement had a C type among its bases, or a
    pcc class is a mixin of such a class."""
    if _ptr_is_class(from_cls) and (_ptr_is_class(receiver) or _special_native_instance(receiver)):
        return null()
    return pcc_capi_super_start(receiver, from_cls)


def _super_c_getattr(start, from_cls, receiver, name):
    result = pcc_capi_super_getattr(start, from_cls, receiver, name)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        return _super_raise_missing(name)
    return result


def _super_c_lookup(start, from_cls, name):
    """py_super_lookup when a C type starts the search: the pcc class after
    ``from_cls`` that the frontend compiled the call for."""
    after = pcc_capi_class_to_type(from_cls)
    index: int = 0
    passed: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(start, index)
        if ptr_is_null(entry) != 0:
            break
        if passed != 0:
            owner = pcc_capi_class_type_owner(entry)
            if ptr_is_null(owner) == 0:
                method = _own_method(owner, name)
                if ptr_is_null(method) == 0:
                    return method
        if ptr_eq(entry, after) != 0:
            passed = 1
        index = index + 1
    return _super_raise_missing(name)


@c_abi_export("py_super_lookup")
def py_super_lookup(start_cls, from_cls, name):
    """The method-table entry ``super(from_cls, obj).name`` resolves to.

    ``start_cls`` is ``type(obj)`` (or ``obj`` for a class receiver). A NULL
    result always carries CPython's exception.
    """
    if ptr_is_null(name) == 0 and not _ptr_is_class(start_cls):
        c_start = pcc_capi_super_start(start_cls, from_cls)
        if ptr_is_null(c_start) == 0:
            return _super_c_lookup(c_start, from_cls, name)
    if not _ptr_is_class(from_cls):
        return _super_raise_not_type(from_cls)
    if ptr_is_null(name) != 0:
        py_raise_owned(py_exc_new(3, cstr("super(): attribute name is NULL")))
        return null()
    if not _ptr_is_class(start_cls):
        return _super_raise_not_subtype(null(), start_cls, from_cls)
    start_cls = start_cls
    from_cls = from_cls
    start: int = _super_mro_index(start_cls, from_cls)
    if start < 0:
        return _super_raise_not_subtype(null(), start_cls, from_cls)
    n_mro: int = load_i32(start_cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(start_cls, PYCLASSOBJECT_MRO_OFFSET)
    j: int = start + 1
    while j < n_mro:
        m = pcc_gc_load_ptr(start_cls, ptr_add(mro, j * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            n_methods: int = load_i32(m, PYCLASSOBJECT_N_METHODS_OFFSET)
            methods = load_ptr(m, PYCLASSOBJECT_METHODS_OFFSET)
            k: int = 0
            while k < n_methods:
                m_off: int = k * PYCLASSMETHOD_SIZE
                m_name = load_ptr(methods, m_off + PYCLASSMETHOD_NAME_OFFSET)
                if _strs_eq(m_name, name) != 0:
                    method_slot = ptr_add(
                        methods,
                        m_off + PYCLASSMETHOD_FUNC_OFFSET,
                    )
                    func = load_ptr(method_slot, 0)
                    store_ptr(method_slot, 0, func)
                    return func
                k = k + 1
        j = j + 1
    return _super_raise_missing(name)


@c_abi_export("py_super_getattr")
def py_super_getattr(start_cls, from_cls, receiver, name):
    """``super(from_cls, receiver).name`` with CPython's descriptor binding.

    The search starts after ``from_cls`` in ``start_cls``'s MRO and reads each
    class's own namespace, so it needs no compile-time knowledge of the bases.
    A function binds to an instance receiver; for a receiver that is the start
    type itself (a classmethod's ``cls``) it stays a plain function; other
    descriptors (classmethod, staticmethod, property, ``__get__``) bind with
    the start type as owner. Returns a NEW reference.
    """
    if ptr_is_null(name) == 0:
        c_start = _super_c_start(receiver, from_cls)
        if ptr_is_null(c_start) == 0:
            return _super_c_getattr(c_start, from_cls, receiver, name)
    if not _ptr_is_class(from_cls):
        return _super_raise_not_type(from_cls)
    if ptr_is_null(name) != 0:
        py_raise_owned(py_exc_new(3, cstr("super(): attribute name is NULL")))
        return null()
    if ptr_is_null(start_cls) != 0:
        start_cls = _super_start_type(receiver, from_cls)
    start: int = -1
    if ptr_is_null(start_cls) == 0 and _ptr_is_class(start_cls):
        start_cls = start_cls
        start = _super_mro_index(start_cls, from_cls)
    if start < 0:
        return _super_raise_not_subtype(receiver, start_cls, from_cls)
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
    root = global_load_ptr("py_object_root_cache")
    j: int = start + 1
    while ptr_is_null(found) != 0 and ptr_is_null(blocked) != 0 and j < n_mro:
        m = pcc_gc_load_ptr(start_cls, ptr_add(mro, j * C_POINTER_SIZE))
        if ptr_is_null(m) == 0:
            attrs = py_class_attrs_dict(m, 0)
            if ptr_is_null(attrs) == 0:
                found = py_dict_get(attrs, key)
            if ptr_is_null(found) != 0 and py_err_occurred() == 0:
                # Builtin bases answer from CPython's namespace.
                table = _builtin_base_names(m)
                if ptr_is_null(table) == 0 and _names_contain(table, name) != 0:
                    namespace_index: int = _builtin_namespace_index(m)
                    if namespace_index >= 0:
                        found = _builtin_namespace_get(namespace_index, name)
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
        return _super_raise_missing(name)
    instance = receiver
    if ptr_eq(receiver, start_cls) != 0:
        instance = null()
    if is_tagged_int(found) == 0 and load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        if ptr_is_null(instance) != 0 or _function_binds_instance(found) == 0:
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


def _super_object_getattribute_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # super_getattro: the search after the stored class, except for the names
    # the object answers itself.
    receiver = py_tuple_get(args, 0)
    name = py_tuple_get(args, 1)
    text = py_str_utf8(name)
    result = null()
    if _names_contain(cstr(" __class__ __thisclass__ __self__ __self_class__ "), text) != 0:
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


@c_abi_export("py_super_type_init")
def py_super_type_init(cls) -> None:
    """Give the new ``super`` class its attribute lookup, before anyone sees it."""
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
        start = _super_start_type(receiver, from_cls)
        if ptr_is_null(start) != 0 or _super_mro_index(start, from_cls) < 0:
            return _super_raise_not_subtype(receiver, start, from_cls)
    cls = py_builtin_type_for_tag(-3)
    if ptr_is_null(cls) != 0:
        return null()
    made = py_instance_new(cls)
    py_decref(cls)
    if ptr_is_null(made) == 0:
        py_instance_setattr(made, cstr("__thisclass__"), from_cls)
        py_instance_setattr(made, cstr("__self__"), receiver)
        py_instance_setattr(made, cstr("__self_class__"), start)
    return made


pcc_class_retire_metaclass = extern("pcc_class_retire_metaclass", (c_ptr,), c_void)
pcc_class_abort_definition_slots = extern("pcc_class_abort_definition_slots", (c_ptr,), c_void)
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


def _class_subclasses(cls):
    """NEW list: the live classes whose bases include ``cls``, oldest first."""
    result = py_list_new(0)
    if ptr_is_null(result) != 0:
        return null()
    is_exception: int = 1 if _exception_class_index(cls) >= 0 else 0
    if is_exception != 0 and _append_exception_subclasses(result, cls) != 0:
        py_decref(result)
        return null()
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_int")) != 0:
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
        if (_class_has_direct_base(candidate, cls) != 0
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
            if ptr_is_null(v) == 0:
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
        pcc_gc_store_ptr(o, _instance_reserved_owner_slot(o, cls), null())
        payload_slot = _instance_builtin_payload_slot(o, cls)
        if ptr_is_null(payload_slot) == 0:
            pcc_gc_store_ptr(o, payload_slot, null())
        # Release the class (py_instance_new) once its layout is no longer
        # read. Reload it: the releases above may have run code that moved it.
        owner_class = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        store_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET, null())
        if ptr_is_null(owner_class) == 0:
            py_decref(owner_class)
    delayed_zpage_note: int = 0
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
    value = pcc_gc_note_relocation_read(pcc_gc_load_ptr(null(), borrowed))
    store_ptr(borrowed, 0, value)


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
    value = pcc_gc_note_relocation_read(pcc_gc_load_ptr(null(), borrowed))
    store_ptr(borrowed, 0, value)


def _class_construct_equal(roots, borrowed, sequence: int, index: int) -> int:
    pcc_py_gc_minor_graph_lock()
    owners = pcc_gc_load_ptr(null(), ptr_add(roots, 16))
    items = pcc_gc_load_ptr(owners, ptr_add(owners, 24 + sequence * C_POINTER_SIZE))
    value = pcc_gc_load_ptr(items, ptr_add(items, 24 + index * C_POINTER_SIZE))
    candidate = pcc_gc_load_ptr(null(), borrowed)
    result: int = ptr_eq(value, candidate)
    pcc_py_gc_minor_graph_unlock()
    return result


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
    attributes live in the instance dictionary. The instance keeps the one
    field layout the bases share, so the bases' compiled methods find their
    fields at the same slots. Bases whose field layouts disagree raise
    CPython's lay-out conflict TypeError.

    A C extension type among the bases (protobuf's
    ``class GeneratedProtocolMessageType(_message.MessageMeta)``) takes no
    part in the native class: the class body runs into a class built from
    the other bases, which keeps every base in ``__pcc_native_bases__``.
    py_class_finish_native_bases then makes the class CPython's
    type.__new__ makes, a C heap type deriving from the extension type.
    """
    out = stack_alloc(C_POINTER_SIZE)
    store_ptr(out, 0, null())
    layout_n: int = _runtime_bases_layout(bases, n_bases, out)
    if layout_n < 0:
        return null()
    if _runtime_native_base_count(bases, n_bases) != 0:
        return _runtime_class_over_native_bases(name, bases, n_bases, load_ptr(out, 0), layout_n)
    cls = py_class_new(name, bases, n_bases, load_ptr(out, 0), layout_n)
    if ptr_is_null(cls) != 0:
        return cls
    if layout_n > 0 and _runtime_bases_fields_are_slots(bases, n_bases) != 0:
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _SLOT_FIELDS_CLASS_FLAG, "relaxed")
    _class_mark_builtin_roles(cls)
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

    Its slots follow the layout its bases share, as CPython lays a slotted
    class out after its base, and its methods reach them by name; a slot a
    base already lays out stays that base's field. Its instances have no
    ``__dict__`` unless its ``__slots__`` lists one or a base gives them
    one: every base must itself be slots-only, as ``object`` is. A C
    extension type among the bases takes the same path as in
    py_class_new_runtime_layout, the slots becoming the native class's
    fields.
    """
    out = stack_alloc(C_POINTER_SIZE)
    store_ptr(out, 0, null())
    layout_n: int = _runtime_bases_layout(bases, n_bases, out)
    if layout_n < 0:
        return null()
    layout = load_ptr(out, 0)
    fields = malloc((layout_n + n_slots + 1) * C_POINTER_SIZE)
    if ptr_is_null(fields):
        py_raise_owned(py_exc_new(19, cstr("class __slots__: out of memory")))
        return null()
    n_fields: int = 0
    while n_fields < layout_n:
        store_ptr(fields, n_fields * C_POINTER_SIZE, load_ptr(layout, n_fields * C_POINTER_SIZE))
        n_fields = n_fields + 1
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
    if _runtime_bases_fields_are_slots(bases, n_bases) != 0:
        atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _SLOT_FIELDS_CLASS_FLAG, "relaxed")
    _class_mark_builtin_roles(cls)
    if keep_dict != 0:
        return cls
    index = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if (load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) == 0:
            return cls
        index = index + 1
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


def _runtime_bases_layout(bases, n_bases: int, out) -> int:
    """The field layout run-time ``bases`` share: its length, with its names
    stored at ``out``; -1, with the exception set, when there is none. A C
    extension type base lays out no field here."""
    layout = null()
    layout_n: int = 0
    index: int = 0
    while index < n_bases:
        base = pcc_gc_load_ptr(null(), ptr_add(bases, index * C_POINTER_SIZE))
        if not _ptr_is_class(base):
            if (ptr_is_null(base) == 0 and is_tagged_int(base) == 0
                    and pcc_capi_is_type_object_value(base) != 0):
                index = index + 1
                continue
            py_raise_owned(py_exc_new(3, cstr("bases must be types")))
            return -1
        count: int = load_i32(base, PYCLASSOBJECT_N_FIELDS_OFFSET)
        if count > 0:
            names = load_ptr(base, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
            shared: int = count
            if layout_n < shared:
                shared = layout_n
            position: int = 0
            while position < shared:
                if _strs_eq(
                    load_ptr(names, position * C_POINTER_SIZE),
                    load_ptr(layout, position * C_POINTER_SIZE),
                ) == 0:
                    py_raise_owned(py_exc_new(3, cstr("multiple bases have instance lay-out conflict")))
                    return -1
                position = position + 1
            if count > layout_n:
                layout = names
                layout_n = count
        index = index + 1
    store_ptr(out, 0, layout)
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


py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)


def _refuse_final_base(base) -> int:
    """-1 with CPython's TypeError when ``base`` is a builtin type without
    Py_TPFLAGS_BASETYPE."""
    tag: int = py_builtin_type_class_tag(base)
    if (tag != PY_TYPE_BOOL and tag != PY_TYPE_NONE and tag != PY_TYPE_MEMORYVIEW
            and tag != PY_TYPE_FUNC and tag != PY_TYPE_ELLIPSIS and tag != PY_TYPE_NOTIMPLEMENTED
            and tag != -4 and tag != -5
            # slice, range and the iterators CPython does not name (kinds 5-8).
            and ptr_eq(base, global_load_ptr("pcc_slice_cls")) == 0
            and py_iter_adapter_class_kind(base) < 5):
        return 0
    message = stack_alloc(200)
    length: int = _type_new_message_append(message, 0, cstr("type '"))
    length = _type_new_message_append(message, length, load_ptr(base, PYCLASSOBJECT_NAME_OFFSET))
    length = _type_new_message_append(message, length, cstr("' is not an acceptable base type"))
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))
    return -1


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
    if n_fields < 0:
        n_fields = 0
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
        base_index = base_index + 1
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
    user_tag: int = _alloc_user_tag()
    if user_tag < PY_TYPE_NONE:
        _class_require_result(
            null(), cstr("class type tag allocation"),
            cstr("user class type tag space exhausted"),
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
    inherited = inherited & (_STORES_MAY_HOOK | _FIELD_MAY_BE_DESCRIPTOR | _HAS_DATA_DESCRIPTOR)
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
        if (tag == PY_TYPE_LIST or tag == PY_TYPE_SET
                or (flags & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS) != 0):
            py_class_mark_builtin_container_subclass(cls)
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
    """Leave the namespace's ``__slots__``, or NULL, in the module slot."""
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
        _class_attr_exchange(cls, cstr("__qualname__"), null(), displaced)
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


def _class_new_with_slots(name, bases, n_bases: int, declared):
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
            if _strs_eq(text, cstr("__dict__")) != 0:
                keep_dict = 1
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
                  _class_new_with_slots(own_name, base_items, n_bases, declared))
        _special_drop(slots, tokens, _CLASS_OBJECTS_MODULE)
    if _special_adopt(slots, tokens, _CLASS_OBJECTS_RESULT) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("class construction failed"))
    _class_mark_builtin_roles(load_ptr(slots, _CLASS_OBJECTS_RESULT * C_POINTER_SIZE))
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


def _class_fill_cell(cls) -> int:
    """Move ``__classcell__`` out of a new class's namespace and make it the
    ``__class__`` its methods see. 0, or -1 with TypeError set.

    A compiled class body's cell is a list of one item, empty so far.
    """
    attrs = py_class_attrs_dict(cls, 0)
    key = py_str_new(cstr("__classcell__"), 13)
    if ptr_is_null(attrs) != 0 or ptr_is_null(key) != 0:
        return 0
    cell = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(cell) != 0:
        return 0
    status: int = 0
    if (is_tagged_int(cell) != 0 or load_i32(cell, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_LIST
            or py_list_len(cell) != 1):
        shown = py_obj_type_name(cell)
        parts = stack_alloc(3 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("__classcell__ must be a nonlocal cell, not <class '"))
        store_ptr(parts, C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("'>"))
        _super_raise_message(3, parts, 3)
        py_decref(shown)
        status = -1
    else:
        py_list_setitem(cell, 0, cls)
        displaced = stack_alloc(C_POINTER_SIZE)
        status = _class_attr_exchange(cls, cstr("__classcell__"), null(), displaced)
        _class_attr_drop_displaced(load_ptr(displaced, 0))
    py_decref(cell)
    return status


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


@c_abi_export("py_class_mark_slots_only")
def py_class_mark_slots_only(cls) -> None:
    # A tracked class's header flags are shared with the collectors, so the
    # marker is set atomically, on its own class-specific bit. A metaclass
    # can answer a class statement with another object.
    if not _ptr_is_class(cls):
        return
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
    store_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET, PY_TYPE_VALUEBOX)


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
    _class_reserve_payload(cls)
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_CLASS_DICT_SUBCLASS, "relaxed")


# ---- abc: abstract base classes -------------------------------------------
# The class flags and the ABC class global are defined with the module's
# other globals at the top of this file.

py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_frozenset_new = extern("py_frozenset_new", (), c_ptr)
py_set_freeze_unpublished = extern("py_set_freeze_unpublished", (c_ptr,), c_ptr)
py_str_join = extern("py_str_join", (c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)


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


py_abc_metaclass_fill = extern("py_abc_metaclass_fill", (c_ptr,), c_int64)
py_abc_class_created = extern("py_abc_class_created", (c_ptr,), c_int64)


def _abc_captures(count: int, first, second) -> c_ptr:
    """The signature of ``count`` required parameters, two at the most."""
    names = py_tuple_new(count)
    kinds = py_tuple_new(count)
    has_defaults = py_tuple_new(count)
    defaults = py_tuple_new(count)
    wrapper = null()
    if ptr_is_null(names) == 0 and ptr_is_null(kinds) == 0 and ptr_is_null(has_defaults) == 0 and ptr_is_null(defaults) == 0:
        if count < 1 or _object_new_signature_formal(names, kinds, has_defaults, defaults, 0, first, 0):
            if count < 2 or _object_new_signature_formal(names, kinds, has_defaults, defaults, 1, second, 0):
                wrapper = _signature_captures(names, kinds, has_defaults, defaults)
    py_decref(defaults)
    py_decref(has_defaults)
    py_decref(kinds)
    py_decref(names)
    return wrapper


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
            "Helper class that provides a standard way to create an ABC using\ninheritance."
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


py_module_attr_set = extern("py_module_attr_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_compiled_module_register_init = extern("py_compiled_module_register_init", (c_ptr, c_ptr), c_int64)
py_compiled_module_import_by_name = extern("py_compiled_module_import_by_name", (c_ptr,), c_ptr)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)


def _abc_marked_operand(args):
    """NEW first argument with ``__isabstractmethod__`` set; null on error."""
    function = py_tuple_get(args, 0)
    marked: int = _abc_mark_value(function)
    if marked == 0:
        marked = py_obj_setattr(function, cstr("__isabstractmethod__"), py_bool_from_bit(1))
    if marked < 0:
        py_decref(function)
        return null()
    return function


@c_abi_export("pcc_abc_abstractmethod_entry")
def _abc_abstractmethod_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _abc_marked_operand(args)


@c_abi_export("pcc_abc_abstractclassmethod_entry")
def _abc_abstractclassmethod_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    function = _abc_marked_operand(args)
    if ptr_is_null(function) != 0:
        return null()
    result = py_classmethod_new(function)
    py_decref(function)
    return result


@c_abi_export("pcc_abc_abstractstaticmethod_entry")
def _abc_abstractstaticmethod_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    function = _abc_marked_operand(args)
    if ptr_is_null(function) != 0:
        return null()
    result = py_staticmethod_new(function)
    py_decref(function)
    return result


@c_abi_export("pcc_abc_update_abstractmethods_entry")
def _abc_update_abstractmethods_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # A class ABCMeta does not manage is returned unchanged.
    cls = py_tuple_get(args, 0)
    if py_class_init_abc(cls, null(), 0, 0) != 0:
        py_decref(cls)
        return null()
    return cls


@c_abi_export("pcc_abc_get_cache_token_entry")
def _abc_get_cache_token_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # py_abc_runtime.py counts the registrations.
    return py_int_from_i64(atomic_load_i32(global_addr("pcc_abc_registrations"), 0, "acquire"))


def _abc_module_function(name, count: int, formal, entry) -> int:
    captures = _abc_captures(count, formal, null())
    if ptr_is_null(captures) != 0:
        return -1
    function = py_func_new_bound(entry, captures, name, null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    status: int = _abc_set_function_module(function)
    if status == 0:
        status = py_module_attr_set(cstr("abc"), name, function)
    py_decref(function)
    return status


def _abc_set_function_module(function) -> int:
    module = _abc_text(cstr("abc"))
    if ptr_is_null(module) != 0:
        return -1
    status: int = py_obj_setattr(function, cstr("__module__"), module)
    py_decref(module)
    return status


@c_abi_export("py_abc_module_init")
def py_abc_module_init() -> None:
    """Fill the importer's abc namespace with the runtime's definitions."""
    cls = py_abc_class()
    if ptr_is_null(cls) != 0:
        return
    status: int = py_module_attr_set(cstr("abc"), cstr("ABC"), cls)
    if status == 0:
        status = py_module_attr_set(cstr("abc"), cstr("ABCMeta"), _metaclass(cls))
    if status == 0:
        status = _abc_module_function(
            cstr("abstractmethod"), 1, cstr("funcobj"), function_addr("pcc_abc_abstractmethod_entry"))
    if status == 0:
        status = _abc_module_function(
            cstr("abstractclassmethod"), 1, cstr("callable"), function_addr("pcc_abc_abstractclassmethod_entry"))
    if status == 0:
        status = _abc_module_function(
            cstr("abstractstaticmethod"), 1, cstr("callable"), function_addr("pcc_abc_abstractstaticmethod_entry"))
    if status == 0:
        status = _abc_module_function(
            cstr("update_abstractmethods"), 1, cstr("cls"), function_addr("pcc_abc_update_abstractmethods_entry"))
    if status == 0:
        status = _abc_module_function(
            cstr("get_cache_token"), 0, null(), function_addr("pcc_abc_get_cache_token_entry"))
    if status != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("abc: out of memory")))


@c_abi_export("py_abc_abstractmethod")
def py_abc_abstractmethod():
    """``abc.abstractmethod``: a new reference, or NULL with an exception set."""
    module = py_abc_module()
    if ptr_is_null(module) != 0:
        return null()
    value = py_obj_getattr(module, cstr("abstractmethod"))
    py_decref(module)
    return value


@c_abi_export("py_abc_module")
def py_abc_module():
    """A NEW reference to the module whose initializer lives in the runtime."""
    name = cstr("abc")
    cached = py_sys_modules_import_cached(name)
    if ptr_is_null(cached) == 0 or py_err_occurred() != 0:
        return cached
    if py_compiled_module_register_init(name, function_addr("py_abc_module_init")) != 0:
        py_raise_owned(py_exc_new(19, cstr("abc: out of memory")))
        return null()
    return py_compiled_module_import_by_name(name)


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


def _abc_value_is_abstract(value) -> int:
    """CPython's ``getattr(value, "__isabstractmethod__", False)`` for the
    values a class body binds: a function, a classmethod or staticmethod
    (abstract with its function) and a property (abstract when an accessor
    is). Other values are not abstract."""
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
    if _is_extension_value(value):
        # A C extension's function type, such as Cython's.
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
    store_ptr(parts, 5 * C_POINTER_SIZE, _super_class_name(cls))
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
    abstracts = py_set_new()
    if ptr_is_null(abstracts) != 0:
        return -1
    status = _abc_collect_own(cls, abstracts)
    n_bases: int = load_i32(cls, PYCLASSOBJECT_N_BASES_OFFSET)
    bases = load_ptr(cls, PYCLASSOBJECT_BASES_OFFSET)
    index = 0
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
    return py_abc_class_created(cls)


def _abc_concat(left, right):
    """``left + right`` for two strs, consuming both; null on failure."""
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        if ptr_is_null(left) == 0:
            py_decref(left)
        if ptr_is_null(right) == 0:
            py_decref(right)
        return null()
    result = py_obj_add(left, right)
    py_decref(left)
    py_decref(right)
    return result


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
    slots = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(slots, 0, abstracts)
    store_ptr(slots, C_POINTER_SIZE, null())
    status: int = py_obj_sorted_slots(slots, null(), null(), 0, ptr_add(slots, C_POINTER_SIZE))
    py_decref(abstracts)
    names = load_ptr(slots, C_POINTER_SIZE)
    if status != 0 or ptr_is_null(names) != 0:
        if ptr_is_null(names) == 0:
            py_decref(names)
        return null()
    count: int = py_list_len(names)
    separator = _abc_text(cstr("', '"))
    joined = null()
    if ptr_is_null(separator) == 0:
        joined = py_str_join(separator, names)
        py_decref(separator)
    py_decref(names)
    message = _abc_text(cstr("Can't instantiate abstract class "))
    message = _abc_concat(message, _abc_text(load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)))
    if count > 1:
        message = _abc_concat(message, _abc_text(cstr(" without an implementation for abstract methods '")))
    else:
        message = _abc_concat(message, _abc_text(cstr(" without an implementation for abstract method '")))
    message = _abc_concat(message, joined)
    message = _abc_concat(message, _abc_text(cstr("'")))
    if ptr_is_null(message) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("abstract class message: out of memory")))
        return null()
    py_raise_owned(py_exc_new_with_value(3, message))
    py_decref(message)
    return null()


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
    """`obj.name` for an immediate positional call, without a bound object.

    When the cached resolution proves `name` is a plain class function that
    nothing on the instance shadows, return that function and store `obj` in
    `*out_self`; `py_obj_call_method` then calls it with `obj` first, which is
    what the bound method would do.  Otherwise `*out_self` stays NULL and the
    ordinary attribute is returned.  Resolution happens here, before the
    caller evaluates arguments, exactly like the attribute load it replaces.
    """
    store_ptr(out_self, 0, null())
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


@c_abi_export("py_obj_method_has_native_entry")
def py_obj_method_has_native_entry(obj, name, entry) -> int:
    """1 if `obj.name` is a plain method whose native entry is `entry`.

    A caller that expects one class's method asks this about the receiver it
    evaluated, and calls that body directly instead of loading the method.
    It answers from the resolution `py_obj_load_method` records and runs no
    user code. An outcome not recorded yet answers 0: the caller's ordinary
    call then resolves and records it.
    """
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


py_func_try_vector_call_method_roots = extern(
    "py_func_try_vector_call_method_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_ptr
)
py_tuple_from_owned_roots = extern(
    "py_tuple_from_owned_roots", (c_ptr, c_int64, c_ptr), c_int64
)

define_global_i32("pcc_call_value_roots_map", 2)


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


@c_abi_export("py_obj_call_vector_borrowed_roots")
def py_obj_call_vector_borrowed_roots(callable_slot, receiver_slot, sources, count: i64, result_slot, loaded_method: i64) -> i64:
    """Non-consuming invocation using private activation roots.

    The caller proves each source is an authoritative private activation root
    or an individually owned temporary. Neither
    a hit nor a decline consumes any source, including repeated roots.
    """
    if (count <= 0 or count > 8 or ptr_is_null(callable_slot) != 0
            or ptr_is_null(sources) != 0 or ptr_is_null(result_slot) != 0
            or ptr_is_null(load_ptr(result_slot, 0)) == 0
            or (loaded_method != 0 and loaded_method != 1)):
        return i64(_special_error(cstr("invalid borrowed vector call roots")))
    receiver = null()
    if ptr_is_null(receiver_slot) == 0:
        receiver = load_ptr(receiver_slot, 0)
    has_receiver: i64 = 0 if ptr_is_null(receiver) != 0 else 1
    if py_err_occurred() == 0:
        handled = stack_alloc(8)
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


define_global_i32("pcc_call_method_snapshot_frame_map", 3)


@c_abi_export("py_obj_call_method_snapshot")
def py_obj_call_method_snapshot(method, self_obj, args, kwargs, snapshot):
    if ptr_is_null(self_obj) != 0 or ptr_is_null(snapshot) != 0:
        _special_error(cstr("missing prepared method snapshot"))
        return null()
    if ptr_is_null(kwargs) != 0 or ptr_eq(kwargs, global_load_ptr("py_None")) != 0:
        handled = stack_alloc(8)
        result = py_func_try_vector_call_snapshot(method, self_obj, args, snapshot, handled)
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

pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)

pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)


define_global_i32("pcc_bound_callback_frame_map", 11)

pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)

pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)


# Slot-based call boundary. Every managed scratch slot is registered EMPTY
# before reading any incoming operand. Native code pointers live exclusively
# in the untraced lookup record, never in this managed root array.
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)


pcc_gc_register_continuation_root_node = extern(
    "pcc_gc_register_continuation_root_node", (c_ptr, c_ptr), c_ptr
)
pcc_gc_unregister_continuation_root_node = extern(
    "pcc_gc_unregister_continuation_root_node", (c_ptr,), c_void
)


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


def _special_error(message) -> int:
    py_runtime_error_if_unset(cstr("slot-based special call"), message)
    return -1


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
        elif ptr_is_null(owner) == 0:
            attrs = pcc_gc_resolve_root_slot_unlocked(ptr_add(owner, PYCLASSOBJECT_ATTRS_OFFSET), 0)
            if ptr_is_null(attrs) == 0:
                entries = load_ptr(attrs, PYDICTOBJECT_ENTRIES_OFFSET)
                used: int = load_i64(attrs, PYDICTOBJECT_ENTRIES_USED_OFFSET)
                entry: int = 0
                while entry < used:
                    offset: int = entry * DICTENTRY_SIZE
                    # Dictionary entries own their keys. GC3 forwarding must
                    # transfer that slot's reference, not just heal a borrowed
                    # raw copy or overwrite it with the uncounted read barrier.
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


def _special_tuple_item(slots, tokens, index: int, tuple_index: int, item: int) -> int:
    # The tuple has a counted address lease; its inline slot address remains
    # valid while copy_lease acquires its own graph transaction.
    owner = load_ptr(slots, tuple_index * C_POINTER_SIZE)
    source = ptr_add(owner, PYTUPLEOBJECT_ITEMS_OFFSET + item * C_POINTER_SIZE)
    return _special_copy(slots, tokens, index, source, 0)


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


pcc_capi_special_bound = extern("pcc_capi_special_bound", (c_ptr, c_ptr), c_ptr)


def _special_call_c(receiver, name, args_slot, kwargs_slot, result_slot, handled) -> int:
    """py_obj_special_call_slots for an instance of a C type. C code holds the
    object's address, so it stays where it is throughout the call."""
    bound = pcc_capi_special_bound(receiver, name)
    if ptr_is_null(bound) != 0:
        if py_err_occurred() != 0:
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
    only on absence, one on selection or any failure. result_slot receives one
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
    else:
        _special_error(cstr("special-call root registration failed"))
    if status < 0:
        _special_error(cstr("special-call binding failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


# Classes whose call only allocates an instance and runs a compiled __init__,
# with that __init__. NULL there records a class that needs the general call.
# The class epoch retires an entry, and _attr_res_hold reads this layout:
#   +0 class  +8 epoch  +16 __init__, borrowed from the class namespace
define_thread_local_ptr_null("py_plain_class_init_table")
_PLAIN_CLASS_INIT_ENTRIES = 1024
_PLAIN_CLASS_INIT_ENTRY_SIZE = 32


def _plain_class_init_lookup(cls):
    """The borrowed ``__init__`` of a plain class, or NULL.

    Only a program's class whose bases are program classes or object is
    plain. A builtin base, a metaclass and a ``__new__`` have their own say.
    """
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_IMMORTAL | _EXCEPTION_SUBCLASS_CLASS_FLAG | PY_FLAG_CLASS_DICT_SUBCLASS
               | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return null()
    metaclass = _metaclass(cls)
    if ptr_is_null(metaclass) == 0 and py_builtin_type_class_tag(metaclass) != PY_TYPE_CLASS:
        return null()
    if ptr_eq(cls, global_load_ptr("pcc_slice_cls")) != 0 or py_iter_adapter_class_kind(cls) >= 0:
        return null()
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(owner, global_load_ptr("py_object_root_cache")) == 0:
            if ptr_is_null(owner) != 0 or py_builtin_type_class_tag(owner) != -2:
                return null()
            if (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                return null()
        index = index + 1
    if ptr_is_null(py_class_lookup(cls, cstr("__new__"))) == 0:
        return null()
    init = py_class_lookup(cls, cstr("__init__"))
    if ptr_is_null(init) != 0 or is_tagged_int(init) != 0:
        return null()
    if load_i32(init, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    return init


def _plain_class_init(cls):
    """A new reference to the ``__init__`` of a plain class, or NULL."""
    epoch: int = _class_attr_cache_epoch()
    table = global_load_ptr("py_plain_class_init_table")
    if ptr_is_null(table) != 0:
        table = malloc(_PLAIN_CLASS_INIT_ENTRIES * _PLAIN_CLASS_INIT_ENTRY_SIZE)
        if ptr_is_null(table) != 0:
            return null()
        memset(table, 0, _PLAIN_CLASS_INIT_ENTRIES * _PLAIN_CLASS_INIT_ENTRY_SIZE)
        global_store_ptr("py_plain_class_init_table", table)
    entry = ptr_add(
        table,
        ((ptr_to_int(cls) >> 4) & (_PLAIN_CLASS_INIT_ENTRIES - 1)) * _PLAIN_CLASS_INIT_ENTRY_SIZE,
    )
    if ptr_eq(load_ptr(entry, 0), cls) == 0 or load_i32(entry, 8) != epoch:
        init = _plain_class_init_lookup(cls)
        store_ptr(entry, 0, null())
        store_i32(entry, 8, epoch)
        store_ptr(entry, 16, init)
        store_ptr(entry, 0, cls)
    if ptr_is_null(load_ptr(entry, 16)) != 0:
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
    keywords = load_ptr(slots, 3 * C_POINTER_SIZE)
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    if ptr_is_null(keywords) != 0 or ptr_eq(keywords, global_load_ptr("py_None")) != 0:
        store_ptr(slots, 10 * C_POINTER_SIZE, py_func_try_vector_call_method(
            load_ptr(slots, 9 * C_POINTER_SIZE), load_ptr(slots, 6 * C_POINTER_SIZE),
            load_ptr(slots, 2 * C_POINTER_SIZE), handled))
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


@c_abi_export("py_obj_call_slots")
def py_obj_call_slots(callable_slot, args_slot, kwargs_slot, result_slot) -> int:
    """Slot entry for generic calls; raw py_obj_call remains compatibility ABI."""
    if ptr_is_null(callable_slot) != 0 or ptr_is_null(result_slot) != 0:
        return _special_error(cstr("call requires source and output root slots"))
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
# deallocation.
# Entry: +0 class  +8 epoch  +12 selection  +16 borrowed function  +24 name.
define_thread_local_ptr_null("py_attr_special_method_table")
_SPECIAL_METHOD_ENTRIES = 4096
_SPECIAL_METHOD_ENTRY_SIZE = 32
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
_SELECTS_NOTHING = 1
_SELECTS_FUNCTION = 2
_SELECTS_OTHER = 3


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
    return cstr("__eq__")


def _special_method_entry(table, cls, which: int):
    # Four names of one class occupy neighbouring entries; each further group
    # of four is a quarter of the table away.
    index: int = ((ptr_to_int(cls) >> 2) | (which & 3)) + (which >> 2) * (
        _SPECIAL_METHOD_ENTRIES // 4
    )
    index = index & (_SPECIAL_METHOD_ENTRIES - 1)
    return ptr_add(table, index * _SPECIAL_METHOD_ENTRY_SIZE)


def _class_special_selection(cls, which: int):
    """The live record of the method ``cls`` selects for one special name,
    probing and storing it on a miss; NULL only when the table cannot be
    allocated.

    The epoch is read before the probe, so a namespace write during it
    retires the stored record."""
    table = global_load_ptr("py_attr_special_method_table")
    if ptr_is_null(table) == 0:
        entry = _special_method_entry(table, cls, which)
        if ptr_eq(load_ptr(entry, 0), cls) != 0 and load_i32(entry, 24) == which:
            if load_i32(entry, 8) == _class_attr_cache_epoch():
                return entry
    epoch: int = _class_attr_cache_epoch()
    record = stack_alloc(2 * C_POINTER_SIZE)
    selection: int = _SELECTS_OTHER
    function = null()
    pcc_py_gc_minor_graph_lock()
    slot = _special_lookup_locked(cls, _special_method_name(which), record)
    kind: int = load_i64(record, 0)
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
    pcc_py_gc_minor_graph_unlock()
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
    store_i32(entry, 24, which)
    store_ptr(entry, 0, cls)
    return entry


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


@c_abi_export("py_instance_special_function")
def py_instance_special_function(o, which: int, handled):
    """``type(o).__len__(o)`` (``which`` 3), ``__next__`` (10) or
    ``__enter__`` (11) for a native instance whose class's method is a plain
    function with a vector entry: the method's own result, unchecked, or
    NULL with an exception. Stores 1 in ``handled`` for those answers; 0,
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
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return null()
    function = load_ptr(entry, 16)
    py_incref(function)
    result = py_func_try_vector_call_method_roots(function, o, null(), 0, handled)
    py_decref(function)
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
    sources = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(sources, 0, values)
    store_ptr(sources, C_POINTER_SIZE, ptr_add(values, C_POINTER_SIZE))
    store_ptr(sources, 2 * C_POINTER_SIZE, ptr_add(values, 2 * C_POINTER_SIZE))
    function = load_ptr(entry, 16)
    py_incref(function)
    result = py_func_try_vector_call_method_roots(function, o, sources, 3, handled)
    py_decref(function)
    return result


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
    function = _attr_res_hold(entry)
    if ptr_is_null(function) != 0:
        return null()
    result = py_func_try_vector_call_method_roots(function, o, null(), 0, handled)
    py_decref(function)
    if load_i64(handled, 0) == 0 or ptr_is_null(result) != 0:
        return null()
    if ptr_is_null(py_str_payload(result)) != 0:
        py_decref(result)
        py_raise_owned(py_exc_new(3, cstr("string special method returned non-string")))
        return null()
    return result


pcc_class_namespace_acquire_slots = extern(
    "pcc_class_namespace_acquire_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_class_namespace_install_slots = extern(
    "pcc_class_namespace_install_slots", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_store_ptr_plan_init = extern(
    "pcc_gc_store_ptr_plan_init", (c_ptr, c_ptr, c_int64), c_void
)
pcc_gc_store_ptr_plan_commit_locked = extern(
    "pcc_gc_store_ptr_plan_commit_locked", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_store_ptr_plan_finish = extern("pcc_gc_store_ptr_plan_finish", (c_ptr,), c_void)
py_dict_namespace_set_slots = extern(
    "py_dict_namespace_set_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_dict_namespace_del_slots = extern(
    "py_dict_namespace_del_slots", (c_ptr, c_ptr, c_ptr), c_int64
)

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
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_bytes_decode_with_encoding = extern("py_bytes_decode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)


def _str_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # The ordinary native binder resolved cls, *args and **kwargs. args is
    # leased by that binder throughout the raw constructor call.
    return py_str_subclass_new(
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET),
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE),
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET + 2 * C_POINTER_SIZE),
    )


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
    pcc_gc_store_ptr(result, _instance_builtin_payload_slot(result, cls), load_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE))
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
_DIR_SLOT_NAME = 11
_DIR_RESULT = 12
_DIR_FRAME_COUNT = 14

py_obj_sorted_slots = extern(
    "py_obj_sorted_slots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64
)


def _dir_adopt(slots, tokens, index: int) -> int:
    status: int = _special_adopt(slots, tokens, index)
    if status == 0 and py_err_occurred() != 0:
        return -1
    if status == 0 and ptr_is_null(load_ptr(slots, index * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("dir producer returned NULL without an exception"))
    return status


def _class_is_module_locked(cls) -> int:
    # A runtime module is identified by its canonical class, never by its
    # name, package, or attribute spelling. Module subclasses share this path.
    # Lock acquisition can park, so the caller loads both classes afterward
    # and through their authoritative roots.
    module_cls = pcc_gc_load_ptr(
        null(), global_addr("pcc_runtime_module_class_cache")
    )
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


def _class_is_module(cls) -> int:
    if ptr_is_null(global_load_ptr("pcc_runtime_module_class_cache")) != 0:
        return 0
    pcc_py_gc_minor_graph_lock()
    found: int = _class_is_module_locked(cls)
    pcc_py_gc_minor_graph_unlock()
    return found


def _dir_is_module(receiver) -> int:
    if not _special_native_instance(receiver):
        return 0
    # The receiver is already leased.
    pcc_py_gc_minor_graph_lock()
    found: int = _class_is_module_locked(
        pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET)))
    pcc_py_gc_minor_graph_unlock()
    return found


_MODULE_GETATTR_MODULE = 1
_MODULE_GETATTR_HOOK = 2
_MODULE_GETATTR_NAME = 3
_MODULE_GETATTR_ARGS = 4

define_global_i32("pcc_module_getattr_borrowed_map", -1)
define_global_i32("pcc_module_getattr_result_map", 1)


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
        if class_body == 0 or _special_name_equal(load_ptr(key, 0), cstr("__qualname__"), 12) == 0:
            py_dict_set(load_ptr(slots, _DIR_NAMESPACE * C_POINTER_SIZE),
                        load_ptr(key, 0), global_load_ptr("py_None"))
        _special_drop(slots, tokens, _DIR_KEY)
        if py_err_occurred() != 0:
            return -1
        index = index + 1
    _special_drop(slots, tokens, _DIR_KEYS)
    return 0


def _dir_slot_name(slots, tokens) -> int:
    key = load_ptr(slots, _DIR_SLOT_NAME * C_POINTER_SIZE)
    if is_tagged_int(key) != 0 or load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return _special_error(cstr("dir requires a string slot name"))
    size: int = load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET)
    data = py_str_utf8(key)
    if (size > 2 and load_i8(data, 0) == 95 and load_i8(data, 1) == 95
            and (load_i8(data, size - 1) != 95 or load_i8(data, size - 2) != 95)):
        owner = load_ptr(slots, _DIR_BASE * C_POINTER_SIZE)
        name = load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET)
        while load_i8(name, 0) == 95:
            name = ptr_add(name, 1)
        length: int = strlen(name)
        if length > 0:
            if size > 9223372036854775806 - length:
                return _special_error(cstr("slot name is too large"))
            spelling = malloc(1 + length + size)
            if ptr_is_null(spelling) != 0:
                py_raise_owned(py_exc_new(19, cstr("dir slot name allocation failed")))
                return -1
            store_i8(spelling, 0, 95)
            memcpy(ptr_add(spelling, 1), name, length)
            memcpy(ptr_add(spelling, length + 1), data, size)
            status: int = _dir_add_name(slots, tokens, spelling, length + size + 1)
            free(spelling)
            return status
    py_dict_set(load_ptr(slots, _DIR_NAMESPACE * C_POINTER_SIZE), key, global_load_ptr("py_None"))
    return -1 if py_err_occurred() != 0 else 0


def _dir_declared_slots(slots, tokens) -> int:
    declared = ptr_add(slots, _DIR_SLOTS * C_POINTER_SIZE)
    value = load_ptr(declared, 0)
    if is_tagged_int(value) != 0:
        return _special_error(cstr("dir requires a complete slot layout"))
    kind: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if kind == PY_TYPE_STR:
        if _special_copy(slots, tokens, _DIR_SLOT_NAME, declared, 0) != 0:
            return -1
        status: int = _dir_slot_name(slots, tokens)
        _special_drop(slots, tokens, _DIR_SLOT_NAME)
        return status
    if kind == PY_TYPE_TUPLE:
        count: int = py_tuple_len(value)
    elif kind == PY_TYPE_LIST:
        count = py_list_len(value)
    else:
        return _special_error(cstr("dir requires a complete slot layout"))
    index: int = 0
    while index < count:
        target = ptr_add(slots, _DIR_SLOT_NAME * C_POINTER_SIZE)
        if kind == PY_TYPE_TUPLE:
            store_ptr(target, 0, py_tuple_get(load_ptr(declared, 0), index))
        else:
            store_ptr(target, 0, py_list_get(load_ptr(declared, 0), index))
        if _dir_adopt(slots, tokens, _DIR_SLOT_NAME) != 0 or _dir_slot_name(slots, tokens) != 0:
            return -1
        _special_drop(slots, tokens, _DIR_SLOT_NAME)
        index = index + 1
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
    if _names_contain(cstr(' list_iterator tuple_iterator str_ascii_iterator str_iterator bytes_iterator bytearray_iterator list_reverseiterator range_iterator '), type_name) != 0:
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
    if _special_copy(slots, tokens, _DIR_ATTRIBUTES,
                     ptr_add(base, PYCLASSOBJECT_ATTRS_OFFSET), 0) != 0:
        return -1
    attrs = ptr_add(slots, _DIR_ATTRIBUTES * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(attrs, 0)) != 0:
        if builtin != 0:
            return 0
        return _dir_add_layout_names(slots, tokens)
    if _dir_add_keys(slots, tokens, 1) != 0:
        return -1
    if builtin != 0:
        _special_drop(slots, tokens, _DIR_ATTRIBUTES)
        return 0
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
    else:
        # A slot is a descriptor even when it has never held a value. An
        # ordinary inferred field only appears after an instance assignment.
        if _dir_declared_slots(slots, tokens) != 0:
            return -1
    _special_drop(slots, tokens, _DIR_SLOTS)
    _special_drop(slots, tokens, _DIR_ATTRIBUTES)
    return 0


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
_TUPLE_NEW_ITERATOR = 6
_TUPLE_NEW_ITEMS = 7
_TUPLE_NEW_ITEM = 8
_TUPLE_NEW_ERROR = 9
_TUPLE_NEW_INITIALIZER = 10
_TUPLE_NEW_RESULT = 12

define_global_i32("pcc_tuple_new_borrowed_map", -3)
define_global_i32("pcc_tuple_new_result_map", 1)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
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
py_tuple_from_list = extern("py_tuple_from_list", (c_ptr,), c_ptr)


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
    store_ptr(slots, _TUPLE_NEW_ITERATOR * C_POINTER_SIZE, py_obj_iter(source))
    if _special_adopt(slots, tokens, _TUPLE_NEW_ITERATOR) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _TUPLE_NEW_ITERATOR * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("tuple input did not produce an iterator"))
    store_ptr(slots, _TUPLE_NEW_ITEMS * C_POINTER_SIZE, py_list_new(0))
    if _special_adopt(slots, tokens, _TUPLE_NEW_ITEMS) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _TUPLE_NEW_ITEMS * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("tuple accumulation allocation failed"))
    while True:
        store_ptr(slots, _TUPLE_NEW_ITEM * C_POINTER_SIZE,
            py_obj_next(load_ptr(slots, _TUPLE_NEW_ITERATOR * C_POINTER_SIZE)))
        if _special_adopt(slots, tokens, _TUPLE_NEW_ITEM) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _TUPLE_NEW_ITEM * C_POINTER_SIZE)) != 0:
            if py_err_occurred() != 0:
                # Move TLS ownership before builtin-class lookup can park.
                # A raw py_current_exception() argument would otherwise span
                # that lookup without owning the movable exception.
                py_tls_exc_swap_slot(ptr_add(slots, _TUPLE_NEW_ERROR * C_POINTER_SIZE))
                if _special_adopt(slots, tokens, _TUPLE_NEW_ERROR) != 0:
                    return -1
                if py_exc_matches(load_ptr(slots, _TUPLE_NEW_ERROR * C_POINTER_SIZE), py_exc_builtin_class(8)) == 0:
                    py_raise(load_ptr(slots, _TUPLE_NEW_ERROR * C_POINTER_SIZE))
                    return -1
                _special_drop(slots, tokens, _TUPLE_NEW_ERROR)
            break
        py_list_append(load_ptr(slots, _TUPLE_NEW_ITEMS * C_POINTER_SIZE),
            load_ptr(slots, _TUPLE_NEW_ITEM * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        _special_drop(slots, tokens, _TUPLE_NEW_ITEM)
    store_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE,
        py_tuple_from_list(load_ptr(slots, _TUPLE_NEW_ITEMS * C_POINTER_SIZE)))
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
        py_raise_owned(py_exc_new(3, cstr("tuple expected at most 1 argument")))
        return -1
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
    pcc_gc_store_ptr(result, slot, load_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE))
    return -1 if py_err_occurred() != 0 else 0


@c_abi_export("py_tuple_subclass_new")
def py_tuple_subclass_new(cls, args, kwargs):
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


py_obj_issubclass = extern("py_obj_issubclass", (c_ptr, c_ptr), c_int64)
py_obj_issubclass_real = extern("py_obj_issubclass_real", (c_ptr, c_ptr), c_int64)
py_obj_isinstance_real = extern("py_obj_isinstance_real", (c_ptr, c_ptr), c_int64)


def _special_resolve_type(slots, tokens, receiver_index: int, class_index: int) -> int:
    receiver = load_ptr(slots, receiver_index * C_POINTER_SIZE)
    owner_source = null()
    if _ptr_is_class(receiver):
        owner_source = ptr_add(receiver, PYCLASSOBJECT_METACLASS_OFFSET)
    elif _special_native_instance(receiver):
        owner_source = ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET)
    elif ptr_is_null(receiver) == 0:
        # tuple, int, bool and float answer from their type objects'
        # namespaces, so an int beside an int subclass instance (or a float
        # beside an int subclass's NotImplemented) reaches its own method.
        builtin_tag: int = PY_TYPE_INT
        if is_tagged_int(receiver) == 0:
            builtin_tag = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (builtin_tag == PY_TYPE_TUPLE or builtin_tag == PY_TYPE_INT
                or builtin_tag == PY_TYPE_BOOL or builtin_tag == PY_TYPE_FLOAT):
            # Canonical builtin initialization can allocate. The receiver has
            # its own counted lease before this class owner is requested.
            store_ptr(slots, class_index * C_POINTER_SIZE,
                py_builtin_type_for_tag(builtin_tag))
            if _special_adopt(slots, tokens, class_index) != 0:
                return -1
            if ptr_is_null(load_ptr(slots, class_index * C_POINTER_SIZE)) != 0:
                return _special_error(cstr("canonical builtin type is unavailable"))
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


def _binary_selected_attempt(slots, tokens, receiver_index: int, class_index: int,
                             method_index: int, record, argument_index: int, extra_slot) -> int:
    # extra_slot: the caller's authoritative slot of a trailing argument
    # (pow()'s modulus), or NULL for an ordinary binary operation.
    if load_i64(record, 0) == 0:
        return 0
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
    status: int = _special_invoke_selected(
        ptr_add(slots, receiver_index * C_POINTER_SIZE),
        ptr_add(slots, class_index * C_POINTER_SIZE),
        ptr_add(slots, method_index * C_POINTER_SIZE), record,
        ptr_add(slots, _BINARY_ARGS * C_POINTER_SIZE),
        ptr_add(slots, _BINARY_CANDIDATE * C_POINTER_SIZE), null())
    if status != 0:
        return -1
    if _special_adopt(slots, tokens, _BINARY_CANDIDATE) != 0:
        return -1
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
    # Builtin tuple addition/repetition are sequence fallback operations.
    # Give an unrelated/sibling type's numeric reflected method its chance
    # before invoking the sequence descriptor (whose direct call raises on
    # incompatible operands). Do not invent tuple.__radd__ or defer a user
    # override of the left operation.
    if mode == 0 and same_type == 0 and right_first == 0 and load_i64(right_record, 0) != 0:
        operation: int = _tuple_sequence_default_operation(slots, left_record)
        if operation == 13 or operation == 14:
            right_first = 1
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
        # Ordering mode distinguishes two selected methods that declined from
        # a missing builtin descriptor. Use the original owned selection, not
        # a new namespace lookup after either callback may have mutated it.
        exhausted: int = 0
        if mode == 2 and load_i64(left_record, 0) != 0 and load_i64(right_record, 0) != 0:
            exhausted = 2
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
py_tuple_iter_new = extern("py_tuple_iter_new", (c_ptr,), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_delitem = extern("py_obj_delitem", (c_ptr, c_ptr), c_int64)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_or = extern("py_obj_or", (c_ptr, c_ptr), c_ptr)
py_obj_and = extern("py_obj_and", (c_ptr, c_ptr), c_ptr)
py_obj_sub = extern("py_obj_sub", (c_ptr, c_ptr), c_ptr)
py_obj_xor = extern("py_obj_xor", (c_ptr, c_ptr), c_ptr)
py_obj_inplace_op = extern("py_obj_inplace_op", (c_ptr, c_ptr, c_int64), c_ptr)
py_set_new = extern("py_set_new", (), c_ptr)
py_set_clear = extern("py_set_clear", (c_ptr,), c_void)
# list.sort through a method object (defined below), called with raw slots.
_list_sort_call_abi = extern("py_list_sort_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_tuple_getitem = extern("py_tuple_getitem", (c_ptr, c_int64), c_ptr)
py_tuple_slice = extern("py_tuple_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_tuple_count = extern("py_tuple_count", (c_ptr, c_ptr), c_int64)
py_tuple_index_range = extern("py_tuple_index_range", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_tuple_concat = extern("py_tuple_concat", (c_ptr, c_ptr), c_ptr)
py_tuple_repeat = extern("py_tuple_repeat", (c_ptr, c_int64), c_ptr)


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
            scalar = py_obj_index_i64(key)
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
                py_raise_owned(py_exc_new(3, cstr("can only concatenate tuple to tuple")))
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
        scalar = py_obj_index_i64(load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
            py_tuple_repeat(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE), scalar))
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
    if operation == 0:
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
    if matches != 0:
        if _special_select_owned(slots, tokens, 9, cstr("__init__"), 5, record) != 0:
            return -1
        if load_i64(record, 0) != 0:
            if _special_invoke_selected(ptr_add(slots, 4 * C_POINTER_SIZE),
                    ptr_add(slots, 9 * C_POINTER_SIZE), ptr_add(slots, 5 * C_POINTER_SIZE),
                    record, ptr_add(slots, 2 * C_POINTER_SIZE),
                    ptr_add(slots, 12 * C_POINTER_SIZE), ptr_add(slots, 3 * C_POINTER_SIZE)) != 0:
                return -1
            if _special_adopt(slots, tokens, 12) != 0:
                return -1
            if ptr_eq(load_ptr(slots, 12 * C_POINTER_SIZE), global_load_ptr("py_None")) == 0:
                py_raise_owned(py_exc_new(3, cstr("__init__() should return None")))
                return -1
            _special_drop(slots, tokens, 12)
    if py_err_occurred() != 0:
        return -1
    return _special_copy(slots, tokens, 12, ptr_add(slots, 4 * C_POINTER_SIZE), 0)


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


def _tuple_sequence_default_operation(slots, record) -> int:
    if load_i64(record, 0) != 1 and load_i64(record, 0) != 2:
        return 0
    operation: int = 0
    pcc_py_gc_minor_graph_lock()
    function = load_ptr(slots, _BINARY_LEFT_METHOD * C_POINTER_SIZE)
    if ptr_is_null(function) == 0 and is_tagged_int(function) == 0:
        if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
            if ptr_eq(load_ptr(function, _TUPLE_METHOD_ENTRY_OFFSET), _tuple_method_entry) != 0:
                captures = pcc_gc_load_ptr(function, ptr_add(function, _TUPLE_METHOD_CAPTURES_OFFSET))
                if ptr_is_null(captures) == 0:
                    code = pcc_gc_load_ptr(captures, ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
                    if is_tagged_int(code) != 0:
                        operation = untag_int(code)
    pcc_py_gc_minor_graph_unlock()
    return operation



py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)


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

define_global_i32("pcc_str_method_borrowed_map", -1)
define_global_i32("pcc_str_method_result_map", 1)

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
    prefix = cstr("count() argument 1 must be str, not ")
    if operand == _STR_OPERAND_SEARCH:
        if operation == _STR_METHOD_FIND:
            prefix = cstr("find() argument 1 must be str, not ")
    elif operand == _STR_OPERAND_PREFIX:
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
# operations 5-65) share one entry. Each function carries its CPython
# signature, so the native binder applies defaults and keywords before the
# entry runs. A str subclass keeps the str type object in its MRO and its
# value in the payload owner (py_str_payload), so the members reach its
# instances as well.
_STR_MEMBER_FIRST = 5
_STR_MEMBER_LAST = 65
_STR_TYPE_SIGNATURE = 4
_STR_TYPE_WRAPPER = 5
py_str_member_call = extern("py_str_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_str_member_name = extern("py_str_member_name", (c_int64,), c_ptr)
py_str_member_signature = extern("py_str_member_signature", (c_int64,), c_ptr)
py_str_member_is_slot = extern("py_str_member_is_slot", (c_int64,), c_int64)


def _str_type_member_names():
    """Every str method the str type answers for an exact str receiver."""
    return cstr(' count startswith endswith find __len__ upper lower capitalize swapcase title casefold strip lstrip rstrip split rsplit partition rpartition translate removeprefix removesuffix rjust ljust center zfill expandtabs join replace rfind index rindex encode splitlines isdigit isalpha isspace isalnum isupper islower isascii isidentifier isprintable isnumeric isdecimal istitle format format_map __add__ __mul__ __rmul__ __mod__ __rmod__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __contains__ __getitem__ __hash__ __repr__ __str__ __iter__ __format__ __getnewargs__ ')


@c_abi_export("pcc_str_member_entry")
def _str_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # Operation is an immediate tagged integer; read it before any safepoint.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    receiver = py_tuple_get(args, 0)
    if ptr_is_null(receiver) != 0:
        return null()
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
    py_decref(receiver)
    return result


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
py_bytes_member_call = extern("py_bytes_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_bytes_member_name = extern("py_bytes_member_name", (c_int64,), c_ptr)
py_bytes_member_signature = extern("py_bytes_member_signature", (c_int64,), c_ptr)
py_bytes_member_is_slot = extern("py_bytes_member_is_slot", (c_int64,), c_int64)
py_bytes_member_owned = extern("py_bytes_member_owned", (c_int64, c_int64), c_int64)
py_bytes_member_binding = extern("py_bytes_member_binding", (c_int64,), c_int64)
py_bytes_maketrans_member = extern("py_bytes_maketrans_member", (c_ptr,), c_ptr)
py_bytes_fromhex_member = extern("py_bytes_fromhex_member", (c_ptr, c_int64, c_ptr), c_ptr)


def _bytes_type_member_names():
    """Every member of both types that an instance reaches through its type's
    namespace: ``find`` and five bytearray mutators bind in
    py_obj_ops_dispatch, without a type object."""
    return cstr(' __add__ __buffer__ __contains__ __eq__ __ge__ __getitem__ __gt__ __iter__ __le__ __len__ __lt__ __mod__ __mul__ __ne__ __new__ __repr__ __rmod__ __rmul__ __str__ fromhex maketrans capitalize center count decode endswith expandtabs hex index isalnum isalpha isascii isdigit islower isspace istitle isupper join ljust lower lstrip partition removeprefix removesuffix replace rfind rindex rjust rpartition rsplit rstrip split splitlines startswith strip swapcase title translate upper zfill ')


def _bytearray_type_member_names():
    """The members that only bytearray's namespace answers for."""
    return cstr(' take_bytes __alloc__ __delitem__ __hash__ __iadd__ __imul__ __init__ __reduce__ __reduce_ex__ __release_buffer__ __setitem__ __sizeof__ clear copy remove resize ')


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
    # Operation and owning tag are immediate tagged integers.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    owner: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
    binding: int = py_bytes_member_binding(operation)
    if binding == 2:
        return py_bytes_maketrans_member(args)
    receiver = py_tuple_get(args, 0)
    if ptr_is_null(receiver) != 0:
        return null()
    result = null()
    payload = null()
    if binding == 1:
        # A classmethod: the receiver is the class the descriptor bound.
        result = py_bytes_fromhex_member(receiver, owner, args)
        py_decref(receiver)
        return result
    if is_tagged_int(receiver) == 0 and load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) == owner:
        payload = receiver
    elif owner == PY_TYPE_BYTES:
        # A bytes subclass instance: the members compute on the exact
        # bytes it holds, as CPython's work on the bytes part of its layout.
        payload = py_bytes_payload(receiver)
    if ptr_is_null(payload) != 0:
        # A slot wrapper (bytes.__add__) "requires" its type; a method
        # descriptor (bytes.upper) "doesn't apply to" another.
        kind: int = 0 if py_bytes_member_is_slot(operation) != 0 else 1
        _member_receiver_error(kind, _bytes_type_name(owner), py_bytes_member_name(operation), receiver)
    else:
        # The receiver keeps its payload; hold it across allocating helpers.
        py_incref(payload)
        result = py_bytes_member_call(operation, payload, args)
        py_decref(payload)
    py_decref(receiver)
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
        cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
        before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
        py_class_add_method(cls, name, load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE))
        cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
        if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
            return _special_error(cstr("bytes member table publication failed"))
    _special_drop(slots, tokens, _NUMBER_TYPE_DESCRIPTOR)
    _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    _special_drop(slots, tokens, _STR_TYPE_WRAPPER)
    _special_drop(slots, tokens, _STR_TYPE_SIGNATURE)
    _special_drop(slots, tokens, _STR_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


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
        _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    # Failed construction never publishes a half-populated type.
    pcc_gc_store_root(root, load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE))
    return _special_copy(slots, tokens, _STR_TYPE_RESULT,
        ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), 0)


@c_abi_export("py_bytes_type_new")
def py_bytes_type_new(tag: int) -> c_ptr:
    """The bytes (or, for PY_TYPE_BYTEARRAY, bytearray) type object, NEW."""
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
# operations 1-61) follow the same pattern, with __new__ as tuple's. The data
# attributes (real, imag, numerator, denominator) are properties whose getter
# is the member function, as CPython's getset descriptors bind on attribute
# access; int.from_bytes and float.fromhex are classmethods. bool has no namespace of its own: its type object's base is int, so
# int's members reach True and False. A class deriving from int or float keeps
# that type object in its MRO and its value in the appended payload owner
# (py_number_payload), so the members reach its instances as well.
_NUMBER_MEMBER_FIRST = 1
_NUMBER_MEMBER_LAST = 62
_NUMBER_TYPE_DESCRIPTOR = 6
py_number_member_call = extern("py_number_member_call", (c_int64, c_int64, c_ptr, c_ptr), c_ptr)
py_number_member_name = extern("py_number_member_name", (c_int64,), c_ptr)
py_number_member_signature = extern("py_number_member_signature", (c_int64,), c_ptr)
py_number_member_is_data = extern("py_number_member_is_data", (c_int64,), c_int64)
py_number_member_owned = extern("py_number_member_owned", (c_int64, c_int64), c_int64)
py_number_member_is_slot = extern("py_number_member_is_slot", (c_int64,), c_int64)
py_number_member_is_class = extern("py_number_member_is_class", (c_int64,), c_int64)
py_number_class_member_call = extern("py_number_class_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_builtin_type_construct = extern("py_builtin_type_construct", (c_int64, c_ptr, c_ptr), c_ptr)


def _number_type_member_names(tag: int):
    """Every attribute the int (or float) type answers for an exact receiver."""
    if tag == PY_TYPE_COMPLEX:
        return cstr(' real imag conjugate __add__ __sub__ __mul__ __truediv__ __pow__ __radd__ __rsub__ __rmul__ __rtruediv__ __rpow__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __neg__ __pos__ __abs__ __bool__ __hash__ __repr__ __getnewargs__ __format__ __complex__ ')
    if tag == PY_TYPE_FLOAT:
        return cstr(' real imag conjugate as_integer_ratio is_integer hex fromhex __add__ __sub__ __mul__ __truediv__ __floordiv__ __mod__ __divmod__ __pow__ __radd__ __rsub__ __rmul__ __rtruediv__ __rfloordiv__ __rmod__ __rdivmod__ __rpow__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __neg__ __pos__ __abs__ __bool__ __int__ __float__ __trunc__ __floor__ __ceil__ __hash__ __repr__ __getnewargs__ __round__ __format__ __new__ ')
    return cstr(' real imag numerator denominator conjugate bit_length bit_count to_bytes from_bytes as_integer_ratio is_integer __add__ __sub__ __mul__ __truediv__ __floordiv__ __mod__ __divmod__ __pow__ __radd__ __rsub__ __rmul__ __rtruediv__ __rfloordiv__ __rmod__ __rdivmod__ __rpow__ __and__ __or__ __xor__ __lshift__ __rshift__ __rand__ __ror__ __rxor__ __rlshift__ __rrshift__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __neg__ __pos__ __abs__ __bool__ __int__ __float__ __trunc__ __floor__ __ceil__ __hash__ __repr__ __getnewargs__ __invert__ __index__ __round__ __format__ __new__ ')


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
    float subclass instance; complex: a complex). An instance of a C type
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
        return 0 if ptr_is_null(py_number_payload(receiver)) != 0 else 1
    if owner != PY_TYPE_INT:
        return 1 if tag == owner else 0
    return 1 if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL else 0


@c_abi_export("pcc_number_member_entry")
def _number_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # Operation and owning tag are immediate tagged integers.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    owner: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
    receiver = py_tuple_get(args, 0)
    if ptr_is_null(receiver) != 0:
        return null()
    result = null()
    if py_number_member_is_class(operation) != 0:
        # A classmethod: the receiver is the class the descriptor bound.
        result = py_number_class_member_call(operation, receiver, args)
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
    py_decref(receiver)
    return result


# memoryview's members (py_memoryview_runtime, operations 1-38) are installed
# the same way, with their own entry function. Its type has no subclasses.
_VIEW_MEMBER_LAST = 38
py_memoryview_member_call = extern("py_memoryview_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_memoryview_member_name = extern("py_memoryview_member_name", (c_int64,), c_ptr)
py_memoryview_member_operation = extern("py_memoryview_member_operation", (c_ptr,), c_int64)
py_memoryview_member_signature = extern("py_memoryview_member_signature", (c_int64,), c_ptr)
py_memoryview_member_is_data = extern("py_memoryview_member_is_data", (c_int64,), c_int64)
py_memoryview_member_is_slot = extern("py_memoryview_member_is_slot", (c_int64,), c_int64)
py_memoryview_member_is_class = extern("py_memoryview_member_is_class", (c_int64,), c_int64)
py_memoryview_class_member_call = extern("py_memoryview_class_member_call", (c_ptr, c_ptr), c_ptr)


@c_abi_export("pcc_memoryview_member_entry")
def _memoryview_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # Operation and owning tag are immediate tagged integers.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    receiver = py_tuple_get(args, 0)
    if ptr_is_null(receiver) != 0:
        return null()
    result = null()
    if py_memoryview_member_is_class(operation) != 0:
        result = py_memoryview_class_member_call(receiver, args)
    elif (is_tagged_int(receiver) != 0
            or load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_MEMORYVIEW):
        kind: int = 0 if py_memoryview_member_is_slot(operation) != 0 else 1
        _member_receiver_error(kind, cstr("memoryview"), py_memoryview_member_name(operation), receiver)
    else:
        result = py_memoryview_member_call(operation, receiver, args)
    py_decref(receiver)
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


@c_abi_export("pcc_bytes_new_entry")
def _bytes_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _number_new(PY_TYPE_BYTES, args)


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
    elif py_builtin_type_class_tag(cls) != PY_TYPE_BYTEARRAY:
        _number_new_type_error(PY_TYPE_BYTEARRAY, cls, 1)
    else:
        empty = py_tuple_new(0)
        if ptr_is_null(empty) == 0:
            result = py_builtin_type_construct(PY_TYPE_BYTEARRAY, empty, null())
            py_decref(empty)
    py_decref(cls)
    return result


def _number_new_type_error(tag: int, cls: c_ptr, subtype: int) -> c_ptr:
    return _new_receiver_error(_number_type_name(tag), cls, subtype)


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


def _number_new(tag: int, args: c_ptr) -> c_ptr:
    """``int.__new__(cls, *args, **kwargs)`` (or float's or bytes's): the
    value ``int(*args, **kwargs)`` computes, held by a new ``cls`` instance
    when ``cls`` is a subclass. NEW, or NULL with the exception set."""
    cls = py_tuple_get(args, 0)
    positional = py_tuple_get(args, 1)
    keywords = py_tuple_get(args, 2)
    result = null()
    if ptr_is_null(cls) == 0 and ptr_is_null(positional) == 0 and ptr_is_null(keywords) == 0:
        if not _ptr_is_class(cls):
            _number_new_type_error(tag, cls, 0)
        elif tag == PY_TYPE_BYTES and py_class_is_bytes_subclass(cls) == 0:
            _number_new_type_error(tag, cls, 1)
        elif tag == PY_TYPE_MEMORYVIEW and py_builtin_type_class_tag(cls) != tag:
            _number_new_type_error(tag, cls, 1)
        elif tag != PY_TYPE_BYTES and tag != PY_TYPE_MEMORYVIEW and py_class_number_base(cls) != tag:
            _number_new_type_error(tag, cls, 1)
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
            value = py_builtin_type_construct(tag, positional, keywords)
            if ptr_is_null(value) == 0:
                if py_builtin_type_class_tag(cls) == tag:
                    result = value
                else:
                    instance = py_instance_new(cls)
                    if ptr_is_null(instance) == 0:
                        slot = _instance_builtin_payload_slot(instance, cls)
                        if ptr_is_null(slot) != 0:
                            _special_error(cstr("builtin subtype has no payload owner slot"))
                            py_decref(instance)
                        else:
                            pcc_gc_store_ptr(instance, slot, value)
                            result = instance
                    py_decref(value)
    py_decref(keywords)
    py_decref(positional)
    py_decref(cls)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        _special_error(cstr("number construction failed without an exception"))
    return result


py_member_arity_error = extern("py_member_arity_error", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_ptr)
py_slot_wrapper_arity_error = extern("py_slot_wrapper_arity_error", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_ptr)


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
    function of a staticmethod, bytes.maketrans or bytearray.maketrans."""
    if ptr_eq(load_ptr(fn, _TUPLE_METHOD_ENTRY_OFFSET), function_addr("pcc_bytes_member_entry")) == 0:
        return 0
    operation: int = 0
    pcc_py_gc_minor_graph_lock()
    captures = pcc_gc_resolve_root_slot_unlocked(ptr_add(fn, _TUPLE_METHOD_CAPTURES_OFFSET), 0)
    if ptr_is_null(captures) == 0 and is_tagged_int(captures) == 0:
        inner = pcc_gc_resolve_root_slot_unlocked(ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET), 0)
        operation = _member_capture_int(inner, 0)
    pcc_py_gc_minor_graph_unlock()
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
    if tag != PY_TYPE_COMPLEX and _number_type_install_new(slots, tokens, tag) != 0:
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
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)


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
        if load_i32(args, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE and py_tuple_len(args) != 0:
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
    or a type object not built yet; the caller then binds as before."""
    tag: int = PY_TYPE_INT
    if is_tagged_int(receiver) == 0:
        tag = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    root = null()
    table = null()
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        root = _number_type_root(PY_TYPE_INT)
        table = _number_type_member_names(PY_TYPE_INT)
    elif tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX:
        root = _number_type_root(tag)
        table = _number_type_member_names(tag)
    elif tag == PY_TYPE_STR:
        root = global_addr("pcc_type_cls_str")
        table = _str_type_member_names()
    elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        root = _bytes_type_root(tag)
        table = _bytes_type_member_names()
        if tag == PY_TYPE_BYTEARRAY and _names_contain(_bytearray_type_member_names(), name) != 0:
            table = _bytearray_type_member_names()
        elif tag == PY_TYPE_BYTES and _names_contain(_bytes_type_special_names(), name) != 0:
            table = _bytes_type_special_names()
    elif tag == PY_TYPE_MEMORYVIEW:
        if py_memoryview_member_operation(name) == 0:
            return null()
        root = _number_type_root(tag)
    else:
        return null()
    if (ptr_is_null(table) == 0 and _names_contain(table, name) == 0) or _strs_eq(name, cstr("__new__")) != 0:
        return null()
    cls = load_ptr(root, 0)
    if ptr_is_null(cls) != 0:
        return null()
    # The published type's method table holds its methods only: properties
    # and classmethods live in the namespace alone.
    func = _class_lookup_in_mro(cls, name)
    if ptr_is_null(func) != 0 or is_tagged_int(func) != 0:
        return null()
    if load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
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
            source = _special_lookup_locked(load_ptr(slots, 4 * C_POINTER_SIZE), name, record)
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
        # Publication cannot expose an incomplete object: it has not escaped.
        pcc_gc_store_ptr(instance, payload_slot,
            load_ptr(slots, _STRUCTSEQ_VISIBLE * C_POINTER_SIZE))
        pcc_gc_store_ptr(instance, hidden_slot,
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


@c_abi_export("py_frozendict_type_init")
def py_frozendict_type_init(cls) -> int:
    """Make the class the owned frozendict module defines a builtin type: it
    takes no attributes, a class pattern matches its instances themselves and
    a mapping pattern accepts them. Returns 0."""
    if not _ptr_is_class(cls):
        return -1
    py_class_mark_pattern_kind(cls, 2)
    py_class_mark_pattern_kind(cls, 4)
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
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


# ---- slice.indices -----------------------------------------------------------

py_slice_index_i64 = extern("py_slice_index_i64", (c_ptr, c_int64), c_int64)


py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)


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
    cls = py_class_new_builtin(cstr("range"), null(), 0, null(), 0)
    if ptr_is_null(cls) != 0:
        return null()
    member: int = 0
    while member < _RANGE_MEMBERS:
        if _range_install(cls, member) != 0:
            py_runtime_error_if_unset(cstr("range"), cstr("member installation failed"))
            return null()
        member = member + 1
    return cls
