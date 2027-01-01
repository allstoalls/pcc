"""pcc-Python runtime ported from the removed C file py_func.c.

Function object layout (unchanged):
    offset  0   PyObjectHeader (compiler entry roles use header flag bits)
    offset 16   C-API-compatible function prefix, through offset 48; its
                vectorcall word (48) holds the vector-call descriptor
    offset 56   PyNativeFuncEntry
    offset 64   captures tuple
    offset 72   borrowed const char* name, nullable
    offset 80   bound self object, nullable
    offset 88   attributes, nullable
    total size: 96 bytes
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYCLASSOBJECT_NAME_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PY_FLAG_FUNC_ASYNC,
    PY_FLAG_FUNC_AUTO_PARK,
    PY_FLAG_FUNC_CONTINUATION_FACTORY,
    PY_FLAG_FUNC_NATIVE_MEMBER, PY_FLAG_FUNC_TRANSPARENT_CALL,
    PY_FLAG_FUNC_YIELDS,
    PY_TYPE_BOOL,
    PY_TYPE_BYTES,
    PY_TYPE_DICT,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_NONE,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)

from pcc import i64
from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr, c_void
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    call_ptr1,
    call_ptr2,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    define_thread_local_i32,
    function_addr,
    global_addr,
    memset,
    stack_alloc,
    store_i32,
    store_i64,
    cstr,
    global_load_ptr,
    ptr_add,
    is_tagged_int,
    int_to_ptr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    null,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_ptr,
    strlen,
)

py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_bound_dict_update_keywords = extern("py_bound_dict_update_keywords", (c_ptr, c_ptr, c_ptr), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_call_merge_kwargs = extern("py_call_merge_kwargs", (c_ptr, c_ptr), c_ptr)
py_call_validate_kwargs = extern("py_call_validate_kwargs", (c_ptr,), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_method = extern("py_obj_call_method", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_default = extern("py_obj_call_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_abs = extern("py_obj_abs", (c_ptr,), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_code_class = extern("py_code_class", (), c_ptr)
py_func_definition_code = extern("py_func_definition_code", (c_ptr,), c_ptr)
# The function's word for the descriptor of its definition, and that one's
# words; see py_code_object's CODE_*.
_FUNC_DEFINITION_OFFSET = 40
_CODE_QUALNAME = 16
_CODE_PUBLIC_MODULE = 48
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int64)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_int_to_str_obj = extern("py_int_to_str_obj", (c_ptr,), c_ptr)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_gc_retain_alone = extern("pcc_gc_retain_alone", (c_ptr,), c_int64)
pcc_class_method_alone = extern("pcc_class_method_alone", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_class_wrapped_method_alone = extern("pcc_class_wrapped_method_alone", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_call_method_by_words = extern("pcc_call_method_by_words", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_gc_scheduler_root_unregister_handle = extern("pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void)
pcc_gc_foreign_lease_acquire = extern("pcc_gc_foreign_lease_acquire", (c_ptr,), c_int64)
pcc_gc_foreign_lease_release = extern("pcc_gc_foreign_lease_release", (c_ptr, c_int64), c_int64)
pcc_gc_root_copy_lease = extern("pcc_gc_root_copy_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_lease_prepare_locked = extern("pcc_gc_root_copy_lease_prepare_locked", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_root_copy_lease_finish = extern("pcc_gc_root_copy_lease_finish", (c_ptr,), c_void)
pcc_gc_resolve_root_slot_unlocked = extern("pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
py_gen_run_may_park_sync = extern("py_gen_run_may_park_sync", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
py_bound_method_self = extern("py_bound_method_self", (c_ptr,), c_ptr)
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
pcc_is_instance_bound_method = extern("pcc_is_instance_bound_method", (c_ptr,), c_int64)
py_native_member_owner = extern("py_native_member_owner", (c_ptr,), c_ptr)
py_native_member_is_slot = extern("py_native_member_is_slot", (c_ptr,), c_int64)
py_native_member_is_static = extern("py_native_member_is_static", (c_ptr,), c_int64)
py_member_owner_name = extern("py_member_owner_name", (c_ptr,), c_ptr)
py_member_owner = extern("py_member_owner", (c_ptr,), c_ptr)
py_func_type_tag = extern("py_func_type_tag", (c_ptr,), c_int64)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)

# Private frame layout for callable metadata initialization.
_FUNC_METADATA_FUNCTION_SLOT = 0
_FUNC_METADATA_VALUE_SLOT = 1
_FUNC_METADATA_ERROR_SLOT = 2
_FUNC_METADATA_SLOT_COUNT = 3


def _func_metadata_close(
    slots: c_ptr, tokens: c_ptr, handles: c_ptr, registered: int,
) -> None:
    if registered == _FUNC_METADATA_SLOT_COUNT:
        # Save the actual TLS owner before cleanup can invoke a finalizer.
        py_tls_exc_swap_slot(ptr_add(slots, _FUNC_METADATA_ERROR_SLOT * C_POINTER_SIZE))
        index: int = _FUNC_METADATA_VALUE_SLOT
        while index >= _FUNC_METADATA_FUNCTION_SLOT:
            offset: int = index * C_POINTER_SIZE
            slot = ptr_add(slots, offset)
            if pcc_gc_foreign_lease_release(slot, load_i64(tokens, offset)) != 0:
                pcc_platform_abort()
                return
            store_i64(tokens, offset, 0)
            pcc_gc_store_root(slot, null())
            index = index - 1
        py_clear_exception()
        py_tls_exc_swap_slot(ptr_add(slots, _FUNC_METADATA_ERROR_SLOT * C_POINTER_SIZE))
    index = registered - 1
    while index >= 0:
        pcc_gc_scheduler_root_unregister_handle(
            load_ptr(handles, index * C_POINTER_SIZE)
        )
        index = index - 1


def _func_metadata_set_text(
    slots: c_ptr, tokens: c_ptr, attribute: c_ptr, text: c_ptr,
) -> int:
    value_slot = ptr_add(slots, _FUNC_METADATA_VALUE_SLOT * C_POINTER_SIZE)
    # Publish NEW before lease acquisition, error checks or other callbacks.
    store_ptr(value_slot, 0, py_str_new(text, strlen(text)))
    token: int = pcc_gc_foreign_lease_acquire(value_slot)
    if token < 0:
        py_runtime_error_if_unset(
            cstr("function metadata"), cstr("metadata value lease failed")
        )
        return -1
    store_i64(tokens, _FUNC_METADATA_VALUE_SLOT * C_POINTER_SIZE, token)
    if py_err_occurred() != 0 or ptr_is_null(load_ptr(value_slot, 0)) != 0:
        py_runtime_error_if_unset(
            cstr("function metadata"), cstr("metadata string allocation failed")
        )
        return -1
    status: int = py_obj_setattr(
        load_ptr(slots, _FUNC_METADATA_FUNCTION_SLOT * C_POINTER_SIZE), attribute,
        load_ptr(slots, _FUNC_METADATA_VALUE_SLOT * C_POINTER_SIZE),
    )
    if status != 0 or py_err_occurred() != 0:
        py_runtime_error_if_unset(
            cstr("function metadata"), cstr("metadata attribute assignment failed")
        )
        return -1
    if pcc_gc_foreign_lease_release(value_slot, token) != 0:
        pcc_platform_abort()
        return -1
    store_i64(tokens, _FUNC_METADATA_VALUE_SLOT * C_POINTER_SIZE, 0)
    pcc_gc_store_root(value_slot, null())
    return -1 if py_err_occurred() != 0 else 0


@c_abi_export("py_func_init_metadata_slots")
def py_func_init_metadata_slots(callable_slot: c_ptr, definition: c_ptr) -> int:
    """Borrow an authoritative callable slot; record the static descriptor of
    its definition (py_code_object). The names that come from it are made at
    their first read (py_func_definition_name)."""
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(callable_slot) != 0 or ptr_is_null(definition) != 0:
        py_runtime_error_if_unset(cstr("function metadata"), cstr("invalid metadata source"))
        return -1
    # Where no other thread can run, nothing takes the callable from its slot.
    alone: int = pcc_gc_counts_alone()
    token: int = 0
    if alone == 0:
        token = pcc_gc_foreign_lease_acquire(callable_slot)
    if token < 0:
        py_runtime_error_if_unset(cstr("function metadata"), cstr("callable owner lease failed"))
        return -1
    status: int = -1
    function = load_ptr(callable_slot, 0)
    if ptr_is_null(function) != 0 or is_tagged_int(function) != 0:
        py_runtime_error_if_unset(cstr("function metadata"), cstr("invalid callable metadata owner"))
    elif load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        py_runtime_error_if_unset(cstr("function metadata"), cstr("metadata owner is not a function"))
    else:
        store_ptr(function, _FUNC_DEFINITION_OFFSET, definition)
        status = 0
    if alone == 0 and pcc_gc_foreign_lease_release(callable_slot, token) != 0:
        pcc_platform_abort()
        return -1
    return status


@c_abi_export("py_func_definition_name")
def py_func_definition_name(func, name):
    """NEW ``__module__`` or ``__qualname__`` that ``func``, made from a
    definition, has until it is given another one, and which it keeps from
    here on. NULL for any other name or function, or with an exception."""
    definition = load_ptr(func, _FUNC_DEFINITION_OFFSET)
    if ptr_is_null(definition) != 0:
        return null()
    if strcmp(name, cstr("__qualname__")) == 0:
        text = load_ptr(definition, _CODE_QUALNAME)
    elif strcmp(name, cstr("__module__")) == 0:
        text = load_ptr(definition, _CODE_PUBLIC_MODULE)
    else:
        return null()
    value = py_str_new(text, strlen(text))
    if ptr_is_null(value) == 0 and py_obj_setattr(func, name, value) != 0:
        py_decref(value)
        return null()
    return value


@c_abi_export("py_func_init_metadata_names")
def _func_init_metadata(callable_slot: c_ptr, module_name: c_ptr, qualname: c_ptr) -> int:
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(callable_slot) != 0 or ptr_is_null(module_name) != 0:
        py_runtime_error_if_unset(
            cstr("function metadata"), cstr("invalid metadata source")
        )
        return -1
    slots = stack_alloc(_FUNC_METADATA_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_FUNC_METADATA_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_FUNC_METADATA_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _FUNC_METADATA_SLOT_COUNT * C_POINTER_SIZE)
    memset(tokens, 0, _FUNC_METADATA_SLOT_COUNT * C_POINTER_SIZE)
    memset(handles, 0, _FUNC_METADATA_SLOT_COUNT * C_POINTER_SIZE)
    registered: int = 0
    while registered < _FUNC_METADATA_SLOT_COUNT:
        slot = ptr_add(slots, registered * C_POINTER_SIZE)
        handle = pcc_gc_scheduler_root_register_handle(slot)
        if ptr_is_null(handle) != 0:
            break
        store_ptr(handles, registered * C_POINTER_SIZE, handle)
        registered = registered + 1
    if registered != _FUNC_METADATA_SLOT_COUNT:
        py_runtime_error_if_unset(
            cstr("function metadata"), cstr("metadata root registration failed")
        )
        _func_metadata_close(slots, tokens, handles, registered)
        return -1
    token: int = pcc_gc_root_copy_lease(
        ptr_add(slots, _FUNC_METADATA_FUNCTION_SLOT * C_POINTER_SIZE), callable_slot
    )
    status: int = -1
    if token < 0:
        py_runtime_error_if_unset(
            cstr("function metadata"), cstr("callable owner transfer failed")
        )
    else:
        store_i64(tokens, _FUNC_METADATA_FUNCTION_SLOT * C_POINTER_SIZE, token)
        function = load_ptr(slots, _FUNC_METADATA_FUNCTION_SLOT * C_POINTER_SIZE)
        if ptr_is_null(function) != 0 or is_tagged_int(function) != 0:
            py_runtime_error_if_unset(
                cstr("function metadata"), cstr("invalid callable metadata owner")
            )
        elif load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
            py_runtime_error_if_unset(
                cstr("function metadata"), cstr("metadata owner is not a function")
            )
        else:
            status = _func_metadata_set_text(slots, tokens, cstr("__module__"), module_name)
            if status == 0:
                status = _func_metadata_set_text(slots, tokens, cstr("__qualname__"), qualname)
    _func_metadata_close(slots, tokens, handles, registered)
    return status


py_func_new_named_raw = extern("py_func_new_named", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_init_metadata_names = extern("py_func_init_metadata_names", (c_ptr, c_ptr, c_ptr), c_int64)

# Fixed construction frame; expression evaluation remains in the caller.
_FUNC_CONSTRUCTION_CAPTURES_SLOT = 0
_FUNC_CONSTRUCTION_SIGNATURE_SLOT = 1
_FUNC_CONSTRUCTION_WRAPPER_SLOT = 2
_FUNC_CONSTRUCTION_ERROR_SLOT = 3
_FUNC_CONSTRUCTION_SLOT_COUNT = 4


def _func_construction_close(
    slots: c_ptr, tokens: c_ptr, handles: c_ptr, registered: int,
) -> None:
    if registered == _FUNC_CONSTRUCTION_SLOT_COUNT:
        py_tls_exc_swap_slot(ptr_add(slots, _FUNC_CONSTRUCTION_ERROR_SLOT * C_POINTER_SIZE))
        index: int = _FUNC_CONSTRUCTION_WRAPPER_SLOT
        while index >= _FUNC_CONSTRUCTION_CAPTURES_SLOT:
            offset: int = index * C_POINTER_SIZE
            slot = ptr_add(slots, offset)
            if pcc_gc_foreign_lease_release(slot, load_i64(tokens, offset)) != 0:
                pcc_platform_abort()
                return
            store_i64(tokens, offset, 0)
            pcc_gc_store_root(slot, null())
            index = index - 1
        py_clear_exception()
        py_tls_exc_swap_slot(ptr_add(slots, _FUNC_CONSTRUCTION_ERROR_SLOT * C_POINTER_SIZE))
    index = registered - 1
    while index >= 0:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, index * C_POINTER_SIZE))
        index = index - 1


def _func_construction_lease_new(slot: c_ptr) -> int:
    # The producer must have stored NEW directly into this registered empty
    # slot, with no intervening call. Return the live token even if TLS is set.
    token: int = pcc_gc_foreign_lease_acquire(slot)
    if token < 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("result lease failed"))
        return token
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("allocation failed"))
    return token


py_tuple_of_values = extern("py_tuple_of_values", (c_ptr, c_int64, c_int64), c_ptr)


def _func_new_signature_alone(captures_slot, signature_slot, entry, name, output_slot) -> int:
    """py_func_new_signature_slots while no other thread can run. The caller's
    slots own the two sources throughout, and the new pair and function have
    each one owner, so nothing here needs a lease or a root of its own."""
    words = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(words, 0, load_ptr(captures_slot, 0))
    store_ptr(words, C_POINTER_SIZE, load_ptr(signature_slot, 0))
    pair = py_tuple_of_values(words, 2, 0)
    if ptr_is_null(pair) == 0:
        store_ptr(output_slot, 0, py_func_new_named_raw(entry, pair, name))
        py_decref(pair)
    if ptr_is_null(load_ptr(output_slot, 0)) != 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("allocation failed"))
        return -1
    return 0 if py_err_occurred() == 0 else -1


@c_abi_export("py_func_new_signature_slots")
def py_func_new_signature_slots(
    captures_slot: c_ptr, signature_slot: c_ptr, entry: c_ptr,
    name: c_ptr, output_slot: c_ptr,
) -> int:
    """Borrow evaluated roots; construct exactly [captures, signature].

    entry/name are static unmanaged ABI pointers. output_slot must be a
    distinct, registered EMPTY owning root. Success publishes one NEW owner.
    On failure it may still own a non-null result; the caller MUST clean it
    up, even when status is negative. Input owners are never retired here.
    NEW publication precedes every poll, lease, diagnostic and cleanup.
    """
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(captures_slot) != 0 or ptr_is_null(signature_slot) != 0 or ptr_is_null(output_slot) != 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("invalid source slot"))
        return -1
    if ptr_eq(output_slot, captures_slot) != 0 or ptr_eq(output_slot, signature_slot) != 0 or ptr_is_null(load_ptr(output_slot, 0)) == 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("output slot must be empty and distinct"))
        return -1
    if pcc_gc_counts_alone() != 0:
        return _func_new_signature_alone(captures_slot, signature_slot, entry, name, output_slot)
    slots = stack_alloc(_FUNC_CONSTRUCTION_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_FUNC_CONSTRUCTION_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_FUNC_CONSTRUCTION_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _FUNC_CONSTRUCTION_SLOT_COUNT * C_POINTER_SIZE)
    memset(tokens, 0, _FUNC_CONSTRUCTION_SLOT_COUNT * C_POINTER_SIZE)
    memset(handles, 0, _FUNC_CONSTRUCTION_SLOT_COUNT * C_POINTER_SIZE)
    registered: int = 0
    while registered < _FUNC_CONSTRUCTION_SLOT_COUNT:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, registered * C_POINTER_SIZE))
        if ptr_is_null(handle) != 0:
            break
        store_ptr(handles, registered * C_POINTER_SIZE, handle)
        registered = registered + 1
    if registered != _FUNC_CONSTRUCTION_SLOT_COUNT:
        py_runtime_error_if_unset(cstr("function construction"), cstr("root registration failed"))
        _func_construction_close(slots, tokens, handles, registered)
        return -1
    captures = ptr_add(slots, _FUNC_CONSTRUCTION_CAPTURES_SLOT * C_POINTER_SIZE)
    signature = ptr_add(slots, _FUNC_CONSTRUCTION_SIGNATURE_SLOT * C_POINTER_SIZE)
    wrapper = ptr_add(slots, _FUNC_CONSTRUCTION_WRAPPER_SLOT * C_POINTER_SIZE)
    token: int = pcc_gc_root_copy_lease(captures, captures_slot)
    if token >= 0:
        store_i64(tokens, _FUNC_CONSTRUCTION_CAPTURES_SLOT * C_POINTER_SIZE, token)
        token = pcc_gc_root_copy_lease(signature, signature_slot)
        if token >= 0:
            store_i64(tokens, _FUNC_CONSTRUCTION_SIGNATURE_SLOT * C_POINTER_SIZE, token)
    if token < 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("source owner copy failed"))
        _func_construction_close(slots, tokens, handles, registered)
        return -1
    store_ptr(wrapper, 0, py_tuple_new(2))
    token = _func_construction_lease_new(wrapper)
    if token >= 0:
        store_i64(tokens, _FUNC_CONSTRUCTION_WRAPPER_SLOT * C_POINTER_SIZE, token)
    status: int = -1
    if token >= 0 and py_err_occurred() == 0:
        py_tuple_set_item(load_ptr(wrapper, 0), 0, load_ptr(captures, 0))
        if py_err_occurred() == 0:
            py_tuple_set_item(load_ptr(wrapper, 0), 1, load_ptr(signature, 0))
            if py_err_occurred() == 0:
                store_ptr(output_slot, 0, py_func_new_named_raw(entry, load_ptr(wrapper, 0), name))
                token = _func_construction_lease_new(output_slot)
                if token >= 0:
                    if pcc_gc_foreign_lease_release(output_slot, token) != 0:
                        pcc_platform_abort()
                        return -1
                    if py_err_occurred() == 0:
                        status = 0
    _func_construction_close(slots, tokens, handles, registered)
    return status


py_static_aggregate_build = extern("py_static_aggregate_build", (c_ptr,), c_ptr)


@c_abi_export("py_func_new_static_def")
def py_func_new_static_def(
    entry: c_ptr, name: c_ptr, captures_desc: c_ptr, definition: c_ptr,
    doc: c_ptr, role: int, cache: c_ptr, output_slot: c_ptr,
) -> int:
    """Construct a capture-free callable from static data in one call.

    What py_func_new_signature_slots makes for each callable, the pair of an
    empty captures tuple and the signature, is the same for every callable of
    one definition: ``captures_desc``, a static aggregate descriptor, gives
    one that is made once. ``doc`` is null or an immortal static str; ``role`` is 0,
    PY_FLAG_FUNC_AUTO_PARK, PY_FLAG_FUNC_CONTINUATION_FACTORY or
    PY_FLAG_FUNC_TRANSPARENT_CALL, with PY_FLAG_FUNC_ASYNC and
    PY_FLAG_FUNC_YIELDS added for the kind of function and
    PY_FLAG_FUNC_BUILTIN for one that CPython has in C; ``cache`` is
    null or the definition-cache global. output_slot follows
    ``py_func_new_signature_slots``: a distinct, registered EMPTY owning
    root; on failure it may own a result the caller must clean up.
    """
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(captures_desc) != 0 or ptr_is_null(output_slot) != 0 or ptr_is_null(load_ptr(output_slot, 0)) == 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("invalid static definition"))
        return -1
    # 0x20000000 is PY_FLAG_FUNC_BUILTIN.
    entry_role: int = role - (role & (PY_FLAG_FUNC_ASYNC | PY_FLAG_FUNC_YIELDS | 0x20000000))
    if entry_role != 0 and entry_role != 8388608 and entry_role != 67108864 and entry_role != 16777216:
        py_runtime_error_if_unset(cstr("function construction"), cstr("invalid static definition"))
        return -1
    captures = py_static_aggregate_build(captures_desc)
    if ptr_is_null(captures) == 0:
        store_ptr(output_slot, 0, py_func_new_named_raw(entry, captures, name))
    current = load_ptr(output_slot, 0)
    if ptr_is_null(current) != 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("allocation failed"))
        return -1
    store_ptr(current, _FUNC_DEFINITION_OFFSET, definition)
    if ptr_is_null(doc) == 0 and py_obj_setattr(current, cstr("__doc__"), doc) != 0:
        return -1
    if py_err_occurred() != 0:
        return -1
    # The role write inserts no safepoint.
    if role != 0:
        atomic_rmw_i32("or", current, PYOBJECTHEADER_FLAGS_OFFSET, role, "relaxed")
    if ptr_is_null(cache) == 0:
        py_incref(current)
        store_ptr(cache, 0, current)
    return 0


# A deferred request is consumed by the actual semantic callee. Ordinary
# function bodies run with synchronous dynamic-call semantics. Transparent
# bind/partial entries forward only their target call through the second lane.
define_thread_local_i32("pcc_native_callable_sync_context", 1)
define_thread_local_i32("pcc_native_callable_forward_context", 1)
define_global_i32("pcc_native_callable_result_frame_map", 11)

# Vector calls. A compiled function's descriptor ``{entry(frame), arity}``
# sits in the C-API prefix's vectorcall word. The entry's root frame holds
# the inner captures tuple, then the positional arguments; codegen names the
# same layout NATIVE_VECTOR_* in codegen/user_function_lowering.py.
_FUNC_VECTOR_DESCRIPTOR_OFFSET = 48
_VECTOR_DESCRIPTOR_ENTRY_OFFSET = 0
_VECTOR_DESCRIPTOR_ARITY_OFFSET = 8
_VECTOR_FRAME_CAPTURES_SLOT = 0
_VECTOR_FRAME_ARGS_SLOT = 1
_VECTOR_FRAME_MAX_ARGS = 8
_VECTOR_FRAME_BYTES = 72
define_global_i32("pcc_vector_call_frame_map", 9)
define_global_ptr_null("pcc_builtin_function_cache")
define_global_i64("pcc_builtin_function_cache_mutex_bits", 0)
define_global_i32("pcc_builtin_function_cache_registered", 0)

py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)


def _checked_func(obj):
    if ptr_is_null(obj):
        return null()
    if is_tagged_int(obj):
        return null()
    if load_i32(obj, 8) != PY_TYPE_FUNC:
        return null()
    return obj


def _is_none_or_null(obj) -> int:
    if ptr_is_null(obj):
        return 1
    if is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_NONE:
        return 1
    return 0


def _is_tuple(obj) -> int:
    if ptr_is_null(obj):
        return 0
    if is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_TUPLE:
        return 1
    return 0


def _is_dict(obj) -> int:
    if ptr_is_null(obj):
        return 0
    if is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_DICT:
        return 1
    return 0


def _func_type_error(message):
    exc = py_exc_new(3, message)
    py_raise(exc)
    if ptr_is_null(exc) == 0:
        py_decref(exc)
    return null()


def _func_runtime_error_if_unset(helper_name, message):
    if py_err_occurred() != 0:
        return null()
    return py_runtime_error_if_unset(helper_name, message)


def _signature_runtime_error_if_unset(fn, message):
    if py_err_occurred() != 0:
        return null()
    context = cstr("py_func_bind_signature")
    if ptr_is_null(fn) == 0 and is_tagged_int(fn) == 0:
        if load_i32(fn, 8) == PY_TYPE_FUNC:
            stored = load_ptr(fn, 72)
            if ptr_is_null(stored) == 0 and load_i8(stored, 0) != 0:
                context = stored
    return _func_runtime_error_if_unset(context, message)


def _kwargs_empty(kwargs) -> int:
    if _is_none_or_null(kwargs) != 0:
        return 1
    if _is_dict(kwargs) == 0:
        return 0
    if py_dict_len(kwargs) == 0:
        return 1
    return 0


def _signature_valid(sig) -> int:
    if _is_tuple(sig) == 0:
        return 0
    sig_len: int = py_tuple_len(sig)
    if sig_len < 5:
        return 0
    # Every native call checks this.  ``sig`` is a tuple of at least five
    # items, so its first slot is read borrowed, and the 25-byte spelling
    # "__pcc_func_signature_v1__" (the str payload starts at offset 40) is
    # compared as three aligned words and a final byte rather than 25 bytes.
    magic = _tuple_borrow_known(sig, 0)
    if ptr_is_null(magic):
        return 0
    if is_tagged_int(magic) != 0:
        return 0
    if load_i32(magic, 8) != PY_TYPE_STR:
        return 0
    if load_i64(magic, 16) != 25:
        return 0
    if load_i64(magic, 40) != 0x75665F6363705F5F:  # "__pcc_fu"
        return 0
    if load_i64(magic, 48) != 0x616E6769735F636E:  # "nc_signa"
        return 0
    if load_i64(magic, 56) != 0x5F31765F65727574:  # "ture_v1_"
        return 0
    if load_i8(magic, 64) != 95:  # "_"
        return 0
    return 1


# The capture-free prepared signature is a compiler-owned immutable tuple
# graph. Keep its actual captures tuple alive across argument callbacks; no
# bound method or copied vector is needed. Legacy/captureful/role-bearing
# functions are deliberately not admitted to this snapshot lane.
def _prepared_method_captures_valid(captures) -> int:
    if _is_tuple(captures) == 0 or py_tuple_len(captures) != 2:
        return 0
    inner = _tuple_borrow_known(captures, 0)
    if _is_tuple(inner) == 0 or py_tuple_len(inner) != 0:
        return 0
    sig = _tuple_borrow_known(captures, 1)
    if _signature_valid(sig) == 0 or py_tuple_len(sig) != 6:
        return 0
    projected = _tuple_borrow_known(sig, 5)
    if _signature_valid(projected) == 0 or py_tuple_len(projected) != 5:
        return 0
    count: int = 0
    part: int = 1
    while part <= 4:
        source = _tuple_borrow_known(sig, part)
        target = _tuple_borrow_known(projected, part)
        if _is_tuple(source) == 0 or _is_tuple(target) == 0:
            return 0
        n: int = py_tuple_len(source)
        if part == 1:
            count = n
        if count <= 0 or n != count or py_tuple_len(target) != count - 1:
            return 0
        if part == 2:
            # A real receiver consumes one ordinary positional formal, not a
            # starred or keyword-only parameter. The full binder is exact.
            receiver_kind = _tuple_borrow_known(source, 0)
            if ptr_eq(receiver_kind, int_to_ptr(1)) == 0 and ptr_eq(receiver_kind, int_to_ptr(3)) == 0:
                return 0
        i: int = 1
        while i < count:
            if ptr_eq(_tuple_borrow_known(source, i), _tuple_borrow_known(target, i - 1)) == 0:
                return 0
            i = i + 1
        part = part + 1
    return 1


define_global_i32("pcc_prepared_method_snapshot_frame_map", 1)


@c_abi_export("py_func_snapshot_method_captures")
def py_func_snapshot_method_captures(method):
    fn = _checked_func(method)
    if ptr_is_null(fn) != 0:
        return null()
    roles: int = load_i32(fn, PYOBJECTHEADER_FLAGS_OFFSET)
    if (roles & (PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0:
        return null()
    if ptr_is_null(load_ptr(fn, 80)) == 0:
        return null()
    slots = stack_alloc(C_POINTER_SIZE)
    store_ptr(slots, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_prepared_method_snapshot_frame_map"), slots)
    pcc_gc_store_root(slots, pcc_gc_load_ptr(fn, ptr_add(fn, 64)))
    if _prepared_method_captures_valid(load_ptr(slots, 0)) == 0:
        pcc_gc_store_root(slots, null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(slots)


def _code_set_owned_attr(code, name, value) -> int:
    if ptr_is_null(value):
        return -1
    rc: int = py_obj_setattr(code, name, value)
    py_decref(value)
    return rc


def _code_kind_flags(func) -> int:
    """What calling the function makes: CO_GENERATOR (0x20), CO_COROUTINE
    (0x80), CO_ASYNC_GENERATOR (0x200), or 0 for the result itself."""
    header: int = load_i32(func, PYOBJECTHEADER_FLAGS_OFFSET)
    if (header & PY_FLAG_FUNC_YIELDS) != 0:
        return 512 if (header & PY_FLAG_FUNC_ASYNC) != 0 else 32
    return 128 if (header & PY_FLAG_FUNC_ASYNC) != 0 else 0


@c_abi_export("py_func_attach_code_metadata")
def py_func_attach_code_metadata(func, signature, name) -> int:
    if ptr_is_null(func) or is_tagged_int(func):
        return -1
    if load_i32(func, 8) != PY_TYPE_FUNC or _signature_valid(signature) == 0:
        return -1

    names = py_tuple_get(signature, 1)
    kinds = py_tuple_get(signature, 2)
    if ptr_is_null(names) or ptr_is_null(kinds):
        if ptr_is_null(names) == 0:
            py_decref(names)
        if ptr_is_null(kinds) == 0:
            py_decref(kinds)
        return -1
    count: int = py_tuple_len(names)
    if py_tuple_len(kinds) != count:
        py_decref(names)
        py_decref(kinds)
        return -1

    argcount: int = 0
    posonlyargcount: int = 0
    kwonlyargcount: int = 0
    flags: int = _code_kind_flags(func)
    i: int = 0
    while i < count:
        kind_obj = py_tuple_get(kinds, i)
        if ptr_is_null(kind_obj):
            py_decref(names)
            py_decref(kinds)
            return -1
        kind: int = py_int_value_i64(kind_obj)
        py_decref(kind_obj)
        if kind == 0 or kind == 1:
            argcount += 1
        if kind == 1:
            posonlyargcount += 1
        if kind == 2:
            kwonlyargcount += 1
        if kind == 3:
            flags = flags | 4
        if kind == 4:
            flags = flags | 8
        i += 1

    varnames = py_tuple_new(count)
    if ptr_is_null(varnames):
        py_decref(names)
        py_decref(kinds)
        return -1
    out_index: int = 0
    group: int = 0
    while group < 4:
        i = 0
        while i < count:
            kind_obj = py_tuple_get(kinds, i)
            if ptr_is_null(kind_obj):
                py_decref(varnames)
                py_decref(names)
                py_decref(kinds)
                return -1
            kind = py_int_value_i64(kind_obj)
            py_decref(kind_obj)
            matches: int = 0
            if group == 0 and (kind == 0 or kind == 1):
                matches = 1
            elif group == 1 and kind == 2:
                matches = 1
            elif group == 2 and kind == 3:
                matches = 1
            elif group == 3 and kind == 4:
                matches = 1
            if matches != 0:
                arg_name = py_tuple_get(names, i)
                if ptr_is_null(arg_name):
                    py_decref(varnames)
                    py_decref(names)
                    py_decref(kinds)
                    return -1
                py_tuple_set_item(varnames, out_index, arg_name)
                py_decref(arg_name)
                out_index += 1
            i += 1
        group += 1

    code_class = py_code_class()
    if ptr_is_null(code_class):
        py_decref(varnames)
        py_decref(names)
        py_decref(kinds)
        return -1
    code = py_instance_new(code_class)
    if ptr_is_null(code):
        py_decref(varnames)
        py_decref(names)
        py_decref(kinds)
        return -1

    if _code_set_owned_attr(code, cstr("co_argcount"), py_int_from_i64(argcount)) != 0:
        py_decref(varnames)
        py_decref(code)
        py_decref(names)
        py_decref(kinds)
        return -1
    if (
        _code_set_owned_attr(
            code, cstr("co_posonlyargcount"), py_int_from_i64(posonlyargcount)
        )
        != 0
    ):
        py_decref(varnames)
        py_decref(code)
        py_decref(names)
        py_decref(kinds)
        return -1
    if (
        _code_set_owned_attr(
            code, cstr("co_kwonlyargcount"), py_int_from_i64(kwonlyargcount)
        )
        != 0
    ):
        py_decref(varnames)
        py_decref(code)
        py_decref(names)
        py_decref(kinds)
        return -1
    if _code_set_owned_attr(code, cstr("co_flags"), py_int_from_i64(flags)) != 0:
        py_decref(varnames)
        py_decref(code)
        py_decref(names)
        py_decref(kinds)
        return -1
    if _code_set_owned_attr(code, cstr("co_varnames"), varnames) != 0:
        py_decref(code)
        py_decref(names)
        py_decref(kinds)
        return -1
    name_value = py_str_new(name, strlen(name))
    if _code_set_owned_attr(code, cstr("co_name"), name_value) != 0:
        py_decref(code)
        py_decref(names)
        py_decref(kinds)
        return -1
    py_decref(names)
    py_decref(kinds)
    # The function has no definition, so ``func.__code__ = code`` would be
    # refused: its code object is one of its own members.
    members = pcc_gc_load_ptr(func, ptr_add(func, 88))
    if ptr_is_null(members):
        members = py_dict_new()
        if ptr_is_null(members):
            py_decref(code)
            return -1
        pcc_gc_store_ptr(func, ptr_add(func, 88), members)
        py_decref(members)
    key = py_str_new(cstr("__code__"), 8)
    if ptr_is_null(key):
        py_decref(code)
        return -1
    py_dict_set(members, key, code)
    py_decref(key)
    py_decref(code)
    return -1 if py_err_occurred() != 0 else 0


def _signature_from_captures(captures, out_actual_slot):
    store_ptr(out_actual_slot, 0, captures)
    if _is_tuple(captures) == 0:
        return null()
    captures_len: int = py_tuple_len(captures)
    if captures_len != 2:
        return null()
    candidate = py_tuple_get(captures, 1)
    if _signature_valid(candidate) == 0:
        if ptr_is_null(candidate) == 0:
            py_decref(candidate)
        return null()
    inner = py_tuple_get(captures, 0)
    if ptr_is_null(inner):
        py_decref(candidate)
        return null()
    store_ptr(out_actual_slot, 0, inner)
    return candidate


@c_abi_export("py_func_get_code_metadata")
def py_func_get_code_metadata(func):
    if ptr_is_null(func) or is_tagged_int(func):
        return null()
    if load_i32(func, 8) != PY_TYPE_FUNC:
        return null()
    code = py_func_definition_code(func)
    if ptr_is_null(code) == 0 or py_err_occurred() != 0:
        return code
    captures = pcc_gc_load_ptr(func, ptr_add(func, 64))
    if _is_tuple(captures) == 0 or py_tuple_len(captures) != 2:
        return null()
    signature = py_tuple_get(captures, 1)
    if _signature_valid(signature) == 0:
        if ptr_is_null(signature) == 0:
            py_decref(signature)
        return null()
    name = load_ptr(func, 72)
    rc: int = py_func_attach_code_metadata(func, signature, name)
    py_decref(signature)
    if rc != 0:
        return null()
    attrs = pcc_gc_load_ptr(func, ptr_add(func, 88))
    if ptr_is_null(attrs):
        return null()
    key = py_str_new(cstr("__code__"), 8)
    if ptr_is_null(key):
        return null()
    code = py_dict_get(attrs, key)
    py_decref(key)
    return code


def _keep_member(func, name, value) -> int:
    """Keep ``value`` as the function's own member ``name``; 0, or -1 with an
    exception."""
    members = pcc_gc_load_ptr(func, ptr_add(func, 88))
    if ptr_is_null(members) != 0:
        members = py_dict_new()
        if ptr_is_null(members) != 0:
            return -1
        pcc_gc_store_ptr(func, ptr_add(func, 88), members)
        py_decref(members)
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return -1
    py_dict_set(members, key, value)
    py_decref(key)
    return -1 if py_err_occurred() != 0 else 0


@c_abi_export("py_func_get_defaults_metadata")
def py_func_get_defaults_metadata(func):
    if ptr_is_null(func) or is_tagged_int(func):
        return null()
    if load_i32(func, 8) != PY_TYPE_FUNC:
        return null()
    captures = pcc_gc_load_ptr(func, ptr_add(func, 64))
    if _is_tuple(captures) == 0 or py_tuple_len(captures) != 2:
        return null()
    signature = py_tuple_get(captures, 1)
    if _signature_valid(signature) == 0:
        if ptr_is_null(signature) == 0:
            py_decref(signature)
        return null()

    kinds = py_tuple_get(signature, 2)
    has_defaults = py_tuple_get(signature, 3)
    defaults = py_tuple_get(signature, 4)
    if (
        ptr_is_null(kinds)
        or ptr_is_null(has_defaults)
        or ptr_is_null(defaults)
    ):
        if ptr_is_null(kinds) == 0:
            py_decref(kinds)
        if ptr_is_null(has_defaults) == 0:
            py_decref(has_defaults)
        if ptr_is_null(defaults) == 0:
            py_decref(defaults)
        py_decref(signature)
        return null()
    count: int = py_tuple_len(kinds)
    if py_tuple_len(has_defaults) != count or py_tuple_len(defaults) != count:
        py_decref(kinds)
        py_decref(has_defaults)
        py_decref(defaults)
        py_decref(signature)
        return null()

    default_count: int = 0
    i: int = 0
    while i < count:
        kind_obj = py_tuple_get(kinds, i)
        has_default_obj = py_tuple_get(has_defaults, i)
        if ptr_is_null(kind_obj) or ptr_is_null(has_default_obj):
            if ptr_is_null(kind_obj) == 0:
                py_decref(kind_obj)
            if ptr_is_null(has_default_obj) == 0:
                py_decref(has_default_obj)
            py_decref(kinds)
            py_decref(has_defaults)
            py_decref(defaults)
            py_decref(signature)
            return null()
        kind: int = py_int_value_i64(kind_obj)
        has_default: int = py_obj_truthy(has_default_obj)
        py_decref(kind_obj)
        py_decref(has_default_obj)
        if (kind == 0 or kind == 1) and has_default != 0:
            default_count += 1
        i += 1

    if default_count == 0:
        out = global_load_ptr("py_None")
        py_incref(out)
    else:
        out = py_tuple_new(default_count)
        if ptr_is_null(out):
            py_decref(kinds)
            py_decref(has_defaults)
            py_decref(defaults)
            py_decref(signature)
            return null()
        out_index: int = 0
        i = 0
        while i < count:
            kind_obj = py_tuple_get(kinds, i)
            has_default_obj = py_tuple_get(has_defaults, i)
            if ptr_is_null(kind_obj) or ptr_is_null(has_default_obj):
                if ptr_is_null(kind_obj) == 0:
                    py_decref(kind_obj)
                if ptr_is_null(has_default_obj) == 0:
                    py_decref(has_default_obj)
                py_decref(out)
                py_decref(kinds)
                py_decref(has_defaults)
                py_decref(defaults)
                py_decref(signature)
                return null()
            kind = py_int_value_i64(kind_obj)
            has_default = py_obj_truthy(has_default_obj)
            py_decref(kind_obj)
            py_decref(has_default_obj)
            if (kind == 0 or kind == 1) and has_default != 0:
                default_obj = py_tuple_get(defaults, i)
                if ptr_is_null(default_obj):
                    py_decref(out)
                    py_decref(kinds)
                    py_decref(has_defaults)
                    py_decref(defaults)
                    py_decref(signature)
                    return null()
                py_tuple_set_item(out, out_index, default_obj)
                py_decref(default_obj)
                out_index += 1
            i += 1

    py_decref(kinds)
    py_decref(has_defaults)
    py_decref(defaults)
    py_decref(signature)
    if _keep_member(func, cstr("__defaults__"), out) != 0:
        py_decref(out)
        return null()
    return out


def _text_add(text, piece):
    """NEW ``text`` + the C string ``piece``; takes ``text``."""
    if ptr_is_null(text) != 0:
        return null()
    part = py_str_new(piece, strlen(piece))
    joined = null()
    if ptr_is_null(part) == 0:
        joined = py_str_concat(text, part)
        py_decref(part)
    py_decref(text)
    return joined


def _text_add_default(text, value):
    """NEW ``text`` + "=" and the value as source; takes ``text``. CPython
    writes <unrepresentable> for a value that is not a literal."""
    text = _text_add(text, cstr("="))
    kind: int = PY_TYPE_INT if is_tagged_int(value) != 0 else load_i32(value, 8)
    if (kind != PY_TYPE_INT and kind != PY_TYPE_NONE and kind != PY_TYPE_STR and kind != PY_TYPE_TUPLE
            and kind != PY_TYPE_BOOL and kind != PY_TYPE_FLOAT and kind != PY_TYPE_BYTES):
        return _text_add(text, cstr("<unrepresentable>"))
    shown = py_obj_repr(value)
    if ptr_is_null(shown) != 0 or ptr_is_null(text) != 0:
        if ptr_is_null(shown) == 0:
            py_decref(shown)
        if ptr_is_null(text) == 0:
            py_decref(text)
        return null()
    joined = py_str_concat(text, shown)
    py_decref(shown)
    py_decref(text)
    return joined


@c_abi_export("py_func_text_signature")
def py_func_text_signature(func):
    """NEW ``__text_signature__`` of a compiled function that stands for a C
    function of CPython, ``($module, a, b=1, /)``; NULL without an exception
    when the function has no signature."""
    captures = pcc_gc_load_ptr(func, ptr_add(func, 64))
    if _is_tuple(captures) == 0 or py_tuple_len(captures) != 2:
        return null()
    signature = py_tuple_get(captures, 1)
    if _signature_valid(signature) == 0:
        if ptr_is_null(signature) == 0:
            py_decref(signature)
        return null()
    names = py_tuple_get(signature, 1)
    kinds = py_tuple_get(signature, 2)
    has_defaults = py_tuple_get(signature, 3)
    defaults = py_tuple_get(signature, 4)
    py_decref(signature)
    text = py_str_new(cstr("($module"), 8)
    slash: int = 0
    star: int = 0
    count: int = py_tuple_len(kinds)
    i: int = 0
    while i < count:
        kind_obj = py_tuple_get(kinds, i)
        kind: int = py_int_value_i64(kind_obj)
        py_decref(kind_obj)
        if kind != 1 and slash == 0:
            slash = 1
            text = _text_add(text, cstr(", /"))
        if kind == 2 and star == 0:
            star = 1
            text = _text_add(text, cstr(", *"))
        text = _text_add(text, cstr(", "))
        if kind == 3:
            star = 1
            text = _text_add(text, cstr("*"))
        elif kind == 4:
            text = _text_add(text, cstr("**"))
        name = py_tuple_get(names, i)
        text = _text_add(text, py_str_utf8(name))
        py_decref(name)
        has_default_obj = py_tuple_get(has_defaults, i)
        if py_obj_truthy(has_default_obj) != 0:
            default_obj = py_tuple_get(defaults, i)
            text = _text_add_default(text, default_obj)
            py_decref(default_obj)
        py_decref(has_default_obj)
        i += 1
    py_decref(names)
    py_decref(kinds)
    py_decref(has_defaults)
    py_decref(defaults)
    if slash == 0:
        text = _text_add(text, cstr(", /"))
    return _text_add(text, cstr(")"))


def _keyword_defaults(signature):
    """NEW dict of the keyword-only defaults in ``signature``, or None."""
    names = py_tuple_get(signature, 1)
    kinds = py_tuple_get(signature, 2)
    has_defaults = py_tuple_get(signature, 3)
    defaults = py_tuple_get(signature, 4)
    out = null()
    count: int = py_tuple_len(kinds)
    i: int = 0
    while i < count and py_err_occurred() == 0:
        kind_obj = py_tuple_get(kinds, i)
        has_default_obj = py_tuple_get(has_defaults, i)
        if py_int_value_i64(kind_obj) == 2 and py_obj_truthy(has_default_obj) != 0:
            if ptr_is_null(out):
                out = py_dict_new()
            name = py_tuple_get(names, i)
            default_obj = py_tuple_get(defaults, i)
            if ptr_is_null(out) == 0:
                py_dict_set(out, name, default_obj)
            py_decref(name)
            py_decref(default_obj)
        py_decref(kind_obj)
        py_decref(has_default_obj)
        i += 1
    py_decref(names)
    py_decref(kinds)
    py_decref(has_defaults)
    py_decref(defaults)
    if py_err_occurred() != 0:
        if ptr_is_null(out) == 0:
            py_decref(out)
        return null()
    if ptr_is_null(out):
        out = global_load_ptr("py_None")
        py_incref(out)
    return out


@c_abi_export("py_func_get_kwdefaults_metadata")
def py_func_get_kwdefaults_metadata(func):
    """NEW ``func.__kwdefaults__``, which the function keeps after the first
    read; NULL without an exception when it has no recorded signature."""
    if ptr_is_null(func) or is_tagged_int(func):
        return null()
    if load_i32(func, 8) != PY_TYPE_FUNC:
        return null()
    captures = pcc_gc_load_ptr(func, ptr_add(func, 64))
    if _is_tuple(captures) == 0 or py_tuple_len(captures) != 2:
        return null()
    signature = py_tuple_get(captures, 1)
    if _signature_valid(signature) == 0:
        if ptr_is_null(signature) == 0:
            py_decref(signature)
        return null()
    out = _keyword_defaults(signature)
    py_decref(signature)
    if ptr_is_null(out):
        return null()
    if _keep_member(func, cstr("__kwdefaults__"), out) != 0:
        py_decref(out)
        return null()
    return out


def _fill_new_defaults(signature, value, keywords: int, has_defaults, defaults) -> None:
    """Items 3 and 4 of another signature like ``signature``, whose calls fill
    in ``value`` (py_func_set_defaults). They are new and hold nothing yet."""
    names = _tuple_borrow_known(signature, 1)
    kinds = _tuple_borrow_known(signature, 2)
    count: int = py_tuple_len(kinds)
    given: int = 0
    if keywords == 0 and _is_tuple(value) != 0:
        given = py_tuple_len(value)
    # The last parameters that take a positional argument get the defaults.
    first: int = 0 - given
    index: int = 0
    while index < count:
        if py_int_value_i64(_tuple_borrow_known(kinds, index)) < 2:
            first = first + 1
        index = index + 1
    place: int = 0
    index = 0
    while index < count:
        kind: int = py_int_value_i64(_tuple_borrow_known(kinds, index))
        flag = _tuple_borrow_known(_tuple_borrow_known(signature, 3), index)
        default = _tuple_borrow_known(_tuple_borrow_known(signature, 4), index)
        found = null()
        if (kind < 2 and keywords == 0) or (kind == 2 and keywords != 0):
            if kind < 2:
                if place >= first:
                    found = _tuple_borrow_known(value, place - first)
                    py_incref(found)
                place = place + 1
            elif _is_dict(value) != 0:
                found = py_dict_get(value, _tuple_borrow_known(names, index))
            flag = global_load_ptr("py_False")
            default = global_load_ptr("py_None")
            if ptr_is_null(found) == 0:
                flag = global_load_ptr("py_True")
                default = found
        py_tuple_set_item(has_defaults, index, flag)
        py_tuple_set_item(defaults, index, default)
        if ptr_is_null(found) == 0:
            py_decref(found)
        index = index + 1


@c_abi_export("py_func_set_defaults")
def py_func_set_defaults(func, value, keywords: int) -> int:
    """Let the calls of ``func`` fill in ``value``: its new ``__defaults__``, a
    tuple, or with ``keywords`` its ``__kwdefaults__``, a dict. None takes
    them away. 0, or -1 with an exception.

    Nothing writes to a signature, so the function gets another one. A call
    that took defaults from the old one holds it (_vector_call_bound)."""
    if ptr_eq(value, global_load_ptr("py_None")) == 0:
        if keywords == 0 and _is_tuple(value) == 0:
            _func_type_error(cstr("__defaults__ must be set to a tuple object"))
            return -1
        if keywords != 0 and _is_dict(value) == 0:
            _func_type_error(cstr("__kwdefaults__ must be set to a dict object"))
            return -1
    captures = pcc_gc_load_ptr(func, ptr_add(func, 64))
    if _is_tuple(captures) == 0 or py_tuple_len(captures) != 2:
        return 0
    signature = _tuple_borrow_known(captures, 1)
    if _signature_valid(signature) == 0:
        return 0
    count: int = py_tuple_len(_tuple_borrow_known(signature, 2))
    size: int = py_tuple_len(signature)
    has_defaults = py_tuple_new(count)
    defaults = py_tuple_new(count)
    fresh = py_tuple_new(size)
    pair = py_tuple_new(2)
    status: int = -1
    if ptr_is_null(has_defaults) == 0 and ptr_is_null(defaults) == 0 and ptr_is_null(fresh) == 0 and ptr_is_null(pair) == 0:
        _fill_new_defaults(signature, value, keywords, has_defaults, defaults)
        index: int = 0
        while index < size:
            part = _tuple_borrow_known(signature, index)
            if index == 3:
                part = has_defaults
            elif index == 4:
                part = defaults
            py_tuple_set_item(fresh, index, part)
            index = index + 1
        py_tuple_set_item(pair, 0, _tuple_borrow_known(captures, 0))
        py_tuple_set_item(pair, 1, fresh)
        if py_err_occurred() == 0:
            pcc_gc_store_ptr(func, ptr_add(func, 64), pair)
            status = 0
    _drop_made(has_defaults)
    _drop_made(defaults)
    _drop_made(fresh)
    _drop_made(pair)
    return status


def _drop_made(made) -> None:
    if ptr_is_null(made) == 0:
        py_decref(made)


@c_abi_export("py_func_redefine")
def py_func_redefine(func, defaults):
    """What running the ``def`` of the compiled ``func`` again makes: another
    function of the same code and cells, whose parameters have ``defaults``,
    a tuple with one item for each (any object where a parameter has no
    default). A new reference, or NULL with an exception set.
    """
    inner_slot = stack_alloc(C_POINTER_SIZE)
    signature = null()
    if ptr_is_null(_checked_func(func)) == 0 and _is_tuple(defaults) != 0:
        signature = _signature_from_captures(pcc_gc_load_ptr(func, ptr_add(func, 64)), inner_slot)
    if ptr_is_null(signature) != 0:
        py_runtime_error_if_unset(cstr("function definition"), cstr("not a compiled function"))
        return null()
    inner = load_ptr(inner_slot, 0)
    made = null()
    fresh = py_tuple_new(5)
    wrapper = py_tuple_new(2)
    if ptr_is_null(fresh) == 0 and ptr_is_null(wrapper) == 0:
        index: int = 0
        while index < 4:
            part = py_tuple_get(signature, index)
            py_tuple_set_item(fresh, index, part)
            py_decref(part)
            index = index + 1
        py_tuple_set_item(fresh, 4, defaults)
        py_tuple_set_item(wrapper, 0, inner)
        py_tuple_set_item(wrapper, 1, fresh)
        made = py_func_new_named_raw(load_ptr(func, 56), wrapper, load_ptr(func, 72))
    if ptr_is_null(fresh) == 0:
        py_decref(fresh)
    if ptr_is_null(wrapper) == 0:
        py_decref(wrapper)
    py_decref(inner)
    py_decref(signature)
    if ptr_is_null(made) != 0:
        return null()
    store_ptr(made, _FUNC_VECTOR_DESCRIPTOR_OFFSET, load_ptr(func, _FUNC_VECTOR_DESCRIPTOR_OFFSET))
    store_ptr(made, _FUNC_DEFINITION_OFFSET, load_ptr(func, _FUNC_DEFINITION_OFFSET))
    roles: int = load_i32(func, PYOBJECTHEADER_FLAGS_OFFSET) & (
        PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY
        | PY_FLAG_FUNC_ASYNC | PY_FLAG_FUNC_YIELDS)
    atomic_rmw_i32("or", made, PYOBJECTHEADER_FLAGS_OFFSET, roles, "relaxed")
    if _func_copy_metadata(made, func, cstr("__doc__")) != 0:
        py_decref(made)
        return null()
    return made


def _func_copy_metadata(target, source, name) -> int:
    value = py_obj_getattr(source, name)
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_obj_setattr(target, name, value)
    py_decref(value)
    return status


def _copy_varargs(args, start: int, nargs: int):
    count: int = nargs - start
    if count < 0:
        count = 0
    out = py_tuple_new(count)
    if ptr_is_null(out):
        return null()
    i: int = 0
    while i < count:
        item = py_tuple_get(args, start + i)
        if ptr_is_null(item):
            py_decref(out)
            return null()
        py_tuple_set_item(out, i, item)
        py_decref(item)
        i = i + 1
    return out


def _tuple_borrow_known(t, i: int):
    return pcc_gc_load_ptr(t, ptr_add(t, 24 + i * 8))


def _copy_varargs_known(args, start: int, nargs: int, fn):
    count: int = nargs - start
    if count < 0:
        count = 0
    out = py_tuple_new(count)
    if ptr_is_null(out):
        return _signature_runtime_error_if_unset(
            fn, cstr("native function varargs tuple allocation returned NULL")
        )
    i: int = 0
    while i < count:
        item = _tuple_borrow_known(args, start + i)
        if ptr_is_null(item):
            _signature_runtime_error_if_unset(
                fn, cstr("native function varargs argument entry is NULL")
            )
            py_decref(out)
            return null()
        py_tuple_set_item(out, i, item)
        i = i + 1
    return out


def _sig_cat(acc, piece):
    """Concatenate two owned strs, releasing both; NULL propagates."""
    if ptr_is_null(acc) or ptr_is_null(piece):
        if ptr_is_null(acc) == 0:
            py_decref(acc)
        if ptr_is_null(piece) == 0:
            py_decref(piece)
        return null()
    out = py_str_concat(acc, piece)
    py_decref(acc)
    py_decref(piece)
    return out


def _sig_lit(text):
    return py_str_new(text, strlen(text))


def _sig_int(value: int):
    boxed = py_int_from_i64(value)
    if ptr_is_null(boxed):
        return null()
    out = py_int_to_str_obj(boxed)
    py_decref(boxed)
    return out


def _sig_quoted(name):
    """NEW ``'name'`` for a borrowed str."""
    py_incref(name)
    return _sig_cat(_sig_cat(_sig_lit(cstr("'")), name), _sig_lit(cstr("'")))


def _sig_name_list(names_list):
    """CPython's list: 'a' / 'a' and 'b' / 'a', 'b', and 'c'."""
    n: int = py_list_len(names_list)
    out = _sig_lit(cstr(""))
    i: int = 0
    while i < n:
        if i > 0:
            if n == 2:
                out = _sig_cat(out, _sig_lit(cstr(" and ")))
            elif i == n - 1:
                out = _sig_cat(out, _sig_lit(cstr(", and ")))
            else:
                out = _sig_cat(out, _sig_lit(cstr(", ")))
        item = py_list_get(names_list, i)
        out = _sig_cat(out, _sig_quoted(item))
        py_decref(item)
        i = i + 1
    return out


def _callable_name(value, name):
    """NEW str ``name`` of a callable object, or NULL without an exception."""
    found = py_obj_getattr(value, name)
    if ptr_is_null(found):
        py_clear_exception()
        return null()
    if is_tagged_int(found) == 0 and load_i32(found, 8) == PY_TYPE_STR:
        return found
    if is_tagged_int(found) == 0:
        py_decref(found)
    return null()


@c_abi_export("py_func_display_name")
def py_func_display_name(fn):
    """NEW str: ``fn.__qualname__`` when set (nested defs, methods), else its
    ``__name__`` -- what reprs and argument errors print."""
    if ptr_is_null(fn) == 0 and is_tagged_int(fn) == 0 and load_i32(fn, 8) == PY_TYPE_FUNC:
        attrs = pcc_gc_load_ptr(fn, ptr_add(fn, 88))
        if ptr_is_null(attrs) == 0:
            key = py_str_new(cstr("__qualname__"), 12)
            if ptr_is_null(key) == 0:
                value = py_dict_get(attrs, key)
                py_decref(key)
                if ptr_is_null(value) == 0:
                    text = py_str_payload(value)
                    py_incref(text)
                    py_decref(value)
                    return text
        named = py_func_definition_name(fn, cstr("__qualname__"))
        if ptr_is_null(named) == 0:
            return named
        stored = load_ptr(fn, 72)
        if ptr_is_null(stored) == 0:
            return py_str_new(stored, strlen(stored))
    elif ptr_is_null(fn) == 0 and is_tagged_int(fn) == 0:
        # What a method made from another callable object prints.
        found = _callable_name(fn, cstr("__qualname__"))
        if ptr_is_null(found):
            found = _callable_name(fn, cstr("__name__"))
        if ptr_is_null(found):
            found = py_str_new(cstr("?"), 1)
        return found
    return py_str_new(cstr("function"), 8)


def _sig_raise(fn, tail):
    """Raise ``TypeError(f"{qualname}() {tail}")``; ``tail`` is owned."""
    return _sig_raise_text(_sig_cat(_sig_cat(py_func_display_name(fn), _sig_lit(cstr("() "))), tail))


def _sig_raise_text(text):
    """Raise ``TypeError(text)`` for an owned str; NULL propagates. Returns NULL."""
    if ptr_is_null(text):
        return _func_type_error(cstr("function argument binding failed"))
    exc = py_exc_new(3, py_str_utf8(text))
    py_decref(text)
    py_raise(exc)
    if ptr_is_null(exc) == 0:
        py_decref(exc)
    return null()


def _sig_kind(kinds, index: int) -> int:
    kind_obj = py_tuple_get(kinds, index)
    if ptr_is_null(kind_obj):
        return -1
    kind: int = py_int_value_i64(kind_obj)
    py_decref(kind_obj)
    return kind


def _sig_has_default(has_defaults, index: int) -> int:
    flag = py_tuple_get(has_defaults, index)
    if ptr_is_null(flag):
        return 0
    out: int = py_obj_truthy(flag)
    py_decref(flag)
    return out


def _signature_diagnostic_open(slots, tokens, handles) -> int:
    memset(slots, 0, 24)
    memset(tokens, 0, 24)
    memset(handles, 0, 24)
    count: int = 0
    while count < 3:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, count * 8))
        if ptr_is_null(handle):
            return count
        store_ptr(handles, count * 8, handle)
        count = count + 1
    return count


def _signature_diagnostic_adopt(slots, tokens) -> int:
    token: int = pcc_gc_foreign_lease_acquire(slots)
    if token < 0:
        return -1
    store_i64(tokens, 0, token)
    return 0


def _signature_diagnostic_copy_signature(slots, tokens) -> int:
    plan = stack_alloc(256)
    prepared: int = 0
    token: int = 0
    pcc_py_gc_minor_graph_lock()
    original = load_ptr(slots, 0)
    captures = null()
    if load_i32(original, 8) == PY_TYPE_FUNC:
        captures = pcc_gc_resolve_root_slot_unlocked(ptr_add(original, 64), 0)
    if _is_tuple(captures) != 0 and load_i64(captures, 16) == 2:
        token = pcc_gc_root_copy_lease_prepare_locked(ptr_add(slots, 8), ptr_add(captures, 32), 0, plan)
        prepared = 1
        if token >= 0:
            store_i64(tokens, 8, token)
    pcc_py_gc_minor_graph_unlock()
    if prepared != 0:
        pcc_gc_root_copy_lease_finish(plan)
    return -1 if token < 0 else 0


def _signature_diagnostic_close(slots, tokens, handles, count: int) -> None:
    if count == 3:
        py_tls_exc_swap_slot(ptr_add(slots, 16))
        index: int = 1
        while index >= 0:
            slot = ptr_add(slots, index * 8)
            if pcc_gc_foreign_lease_release(slot, load_i64(tokens, index * 8)) != 0:
                pcc_platform_abort()
                return
            store_i64(tokens, index * 8, 0)
            pcc_gc_store_root(slot, null())
            index = index - 1
        py_clear_exception()
        py_tls_exc_swap_slot(ptr_add(slots, 16))
    index = 0
    while index < count:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, index * 8))
        index = index + 1


# Declaration snapshots use independent owners for every traversed child.
# The first two slots also match _signature_diagnostic_copy_signature.
_FUNC_DEFAULTS_FUNCTION = 0
_FUNC_DEFAULTS_SIGNATURE = 1
_FUNC_DEFAULTS_VALUES = 2
_FUNC_DEFAULTS_ITEM = 3
_FUNC_DEFAULTS_ERROR = 4
_FUNC_DEFAULTS_COUNT = 5
_FUNC_SNAPSHOT_RELEASE_VALUE = 0
_FUNC_SNAPSHOT_RELEASE_ERROR = 1
_FUNC_SNAPSHOT_RELEASE_COUNT = 2
define_global_i32("pcc_func_snapshot_release_frame_map", 2)


@c_abi_export("py_func_release_default_snapshot")
def py_func_release_default_snapshot(snapshot: c_ptr) -> None:
    """Consume a NEW snapshot owner through a registered frame slot.

    The caller transfers its owned reference; every operation after the
    frame owns it uses the authoritative slot instead of SSA.
    """
    slots = stack_alloc(_FUNC_SNAPSHOT_RELEASE_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _FUNC_SNAPSHOT_RELEASE_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_func_snapshot_release_frame_map"), slots)
    store_ptr(slots, _FUNC_SNAPSHOT_RELEASE_VALUE * C_POINTER_SIZE, snapshot)
    error_slot = ptr_add(slots, _FUNC_SNAPSHOT_RELEASE_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error_slot)
    pcc_gc_store_root(slots, null())
    py_clear_exception()
    py_tls_exc_swap_slot(error_slot)
    pcc_gc_frame_leave(slots)


def _func_defaults_copy_item(source_slot, index: int, result_slot) -> int:
    """Copy one tuple field under the graph lock; return its address lease."""
    plan = stack_alloc(256)
    prepared: int = 0
    token: int = -1
    pcc_py_gc_minor_graph_lock()
    source = pcc_gc_resolve_root_slot_unlocked(source_slot, 0)
    if _is_tuple(source) != 0:
        length: int = load_i64(source, PYTUPLEOBJECT_LEN_OFFSET)
        if index >= 0 and index < length:
            token = pcc_gc_root_copy_lease_prepare_locked(
                result_slot,
                ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE),
                0, plan,
            )
            prepared = 1
    pcc_py_gc_minor_graph_unlock()
    if prepared != 0:
        pcc_gc_root_copy_lease_finish(plan)
    return token


@c_abi_export("py_func_copy_default_slots")
def py_func_copy_default_slots(defaults_slot: c_ptr, index: int, result_slot: c_ptr) -> int:
    """Copy a declaration value between authoritative, independently owned slots."""
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(defaults_slot) != 0 or ptr_is_null(result_slot) != 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("missing default owner slot"))
        return -1
    if ptr_is_null(load_ptr(result_slot, 0)) == 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("default output slot is not empty"))
        return -1
    token: int = _func_defaults_copy_item(defaults_slot, index, result_slot)
    if token < 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("default value owner transfer failed"))
        return -1
    if pcc_gc_foreign_lease_release(result_slot, token) != 0:
        pcc_platform_abort()
        return -1
    if ptr_is_null(load_ptr(result_slot, 0)) != 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("default value is absent"))
        return -1
    return 0


def _func_defaults_close(slots, tokens, handles, registered: int) -> None:
    if registered == _FUNC_DEFAULTS_COUNT:
        error_slot = ptr_add(slots, _FUNC_DEFAULTS_ERROR * C_POINTER_SIZE)
        py_tls_exc_swap_slot(error_slot)
        index: int = _FUNC_DEFAULTS_ITEM
        while index >= _FUNC_DEFAULTS_FUNCTION:
            offset: int = index * C_POINTER_SIZE
            slot = ptr_add(slots, offset)
            if pcc_gc_foreign_lease_release(slot, load_i64(tokens, offset)) != 0:
                pcc_platform_abort()
                return
            store_i64(tokens, offset, 0)
            pcc_gc_store_root(slot, null())
            index = index - 1
        py_clear_exception()
        py_tls_exc_swap_slot(error_slot)
    index = registered - 1
    while index >= 0:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, index * C_POINTER_SIZE))
        index = index - 1


def _func_defaults_fill(slots, tokens, result_slot) -> int:
    signature_slot = ptr_add(slots, _FUNC_DEFAULTS_SIGNATURE * C_POINTER_SIZE)
    values_slot = ptr_add(slots, _FUNC_DEFAULTS_VALUES * C_POINTER_SIZE)
    item_slot = ptr_add(slots, _FUNC_DEFAULTS_ITEM * C_POINTER_SIZE)
    if ptr_is_null(_checked_func(load_ptr(slots, 0))) != 0:
        return -1
    if _signature_diagnostic_copy_signature(slots, tokens) != 0:
        return -1
    token: int = _func_defaults_copy_item(signature_slot, 4, values_slot)
    if token < 0:
        return -1
    store_i64(tokens, _FUNC_DEFAULTS_VALUES * C_POINTER_SIZE, token)
    values = load_ptr(values_slot, 0)
    if _is_tuple(values) == 0:
        return -1
    length: int = load_i64(values, PYTUPLEOBJECT_LEN_OFFSET)
    # Publish NEW before any lease acquisition or allocation error check.
    store_ptr(result_slot, 0, py_tuple_new(length))
    result_token: int = pcc_gc_foreign_lease_acquire(result_slot)
    if result_token < 0:
        return -1
    status: int = -1
    if ptr_is_null(load_ptr(result_slot, 0)) == 0 and py_err_occurred() == 0:
        status = 0
        index: int = 0
        while index < length and status == 0:
            token = _func_defaults_copy_item(values_slot, index, item_slot)
            if token < 0:
                status = -1
            else:
                store_i64(tokens, _FUNC_DEFAULTS_ITEM * C_POINTER_SIZE, token)
                if ptr_is_null(load_ptr(item_slot, 0)) != 0:
                    status = -1
                else:
                    py_tuple_set_item(load_ptr(result_slot, 0), index, load_ptr(item_slot, 0))
                    if py_err_occurred() != 0:
                        status = -1
                if status == 0:
                    if pcc_gc_foreign_lease_release(item_slot, token) != 0:
                        pcc_platform_abort()
                        return -1
                    store_i64(tokens, _FUNC_DEFAULTS_ITEM * C_POINTER_SIZE, 0)
                    pcc_gc_store_root(item_slot, null())
                index = index + 1
    if pcc_gc_foreign_lease_release(result_slot, result_token) != 0:
        pcc_platform_abort()
        return -1
    return status


@c_abi_export("py_func_copy_signature_defaults_slots")
def py_func_copy_signature_defaults_slots(function_slot: c_ptr, result_slot: c_ptr) -> int:
    """Snapshot the full immutable default vector without touching __defaults__."""
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(function_slot) != 0 or ptr_is_null(result_slot) != 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("missing signature owner slot"))
        return -1
    if ptr_is_null(load_ptr(result_slot, 0)) == 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("signature output slot is not empty"))
        return -1
    slots = stack_alloc(_FUNC_DEFAULTS_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_FUNC_DEFAULTS_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_FUNC_DEFAULTS_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _FUNC_DEFAULTS_COUNT * C_POINTER_SIZE)
    memset(tokens, 0, _FUNC_DEFAULTS_COUNT * C_POINTER_SIZE)
    memset(handles, 0, _FUNC_DEFAULTS_COUNT * C_POINTER_SIZE)
    registered: int = 0
    while registered < _FUNC_DEFAULTS_COUNT:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, registered * C_POINTER_SIZE))
        if ptr_is_null(handle) != 0:
            break
        store_ptr(handles, registered * C_POINTER_SIZE, handle)
        registered = registered + 1
    status: int = -1
    if registered == _FUNC_DEFAULTS_COUNT:
        token: int = pcc_gc_root_copy_lease(slots, function_slot)
        if token >= 0:
            store_i64(tokens, 0, token)
            status = _func_defaults_fill(slots, tokens, result_slot)
    if status != 0:
        _func_runtime_error_if_unset(cstr("function defaults"), cstr("signature default snapshot failed"))
    _func_defaults_close(slots, tokens, handles, registered)
    return status


# Native str, bytes, bytearray, int and float methods (py_native_member_owner)
# are method descriptors in CPython, and their argument errors use its
# builtin wording, chosen by the calling convention Argument Clinic gives the
# signature: METH_NOARGS (no argument after the receiver), METH_O (one
# required positional-only argument), _PyArg_CheckPositional (positional-only
# arguments) or _PyArg_UnpackKeywords (keyword-capable ones). A call through
# a bound method object names the receiver's type (``bool.conjugate()``); a
# direct call names the defining type (``int.conjugate()``).
def _member_owner_text(owner, bound):
    """NEW name of the type a NOARGS/METH_O/keyword message shows."""
    if ptr_is_null(bound) == 0:
        receiver = py_bound_method_self(bound)
        if ptr_is_null(receiver) == 0:
            # A classmethod's receiver is its class: F.fromhex().
            text = py_member_owner_name(receiver)
            py_decref(receiver)
            return text
    return _sig_lit(owner)


def _member_described(owner_text, name, tail):
    """NEW ``owner.name() tail``; both strs owned. A function of builtins has
    no owner: NULL."""
    if ptr_is_null(owner_text) != 0:
        text = _sig_lit(name)
    else:
        text = _sig_cat(_sig_cat(owner_text, _sig_lit(cstr("."))), _sig_lit(name))
    text = _sig_cat(text, _sig_lit(cstr("() ")))
    return _sig_cat(text, tail)


def _member_count(count: int, noun):
    """NEW ``count noun`` with CPython's plural: ``1 argument``, ``2 arguments``."""
    text = _sig_cat(_sig_int(count), _sig_lit(cstr(" ")))
    text = _sig_cat(text, _sig_lit(noun))
    if count != 1:
        text = _sig_cat(text, _sig_lit(cstr("s")))
    return text


def _member_given(count: int):
    """NEW `` (count given)``."""
    return _sig_cat(_sig_cat(_sig_lit(cstr(" (")), _sig_int(count)), _sig_lit(cstr(" given)")))


def _member_unbound(owner, name):
    text = _sig_cat(_sig_lit(cstr("unbound method ")), _sig_lit(owner))
    text = _sig_cat(text, _sig_lit(cstr(".")))
    text = _sig_cat(text, _sig_lit(name))
    return _sig_raise_text(_sig_cat(text, _sig_lit(cstr("() needs an argument"))))


def _member_called_unbound(fn) -> int:
    """1 with the TypeError for a builtin type's method called without its
    object ("unbound method dict.get() needs an argument"); 0 for any other
    function."""
    if (load_i32(fn, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_FUNC_NATIVE_MEMBER) == 0:
        return 0
    kind: int = py_func_type_tag(fn)
    owner = py_member_owner(fn)
    if ptr_is_null(owner) != 0 or (kind != -7 and kind != -9):
        return 0
    if kind == -7:
        py_slot_wrapper_arity_error(load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET), load_ptr(fn, 72), -1, 0, 0)
    else:
        _member_unbound(load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET), load_ptr(fn, 72))
    return 1


@c_abi_export("py_member_arity_error")
def py_member_arity_error(owner, name, given: int, minimum: int, maximum: int):
    """Raise CPython's TypeError for native method ``owner.name`` (static C
    strings) whose arguments after the receiver are positional-only, from
    ``minimum`` to ``maximum`` of them, called with ``given``; -1 means
    without a receiver. Returns NULL.

    "unbound method str.upper() needs an argument", METH_NOARGS
    "str.upper() takes no arguments (1 given)", METH_O "str.join() takes
    exactly one argument (0 given)" and _PyArg_CheckPositional "strip
    expected at most 1 argument, got 2".
    """
    if given < 0:
        return _member_unbound(owner, name)
    return _member_positional_error(_sig_lit(owner), name, given, minimum, maximum)


@c_abi_export("py_slot_wrapper_arity_error")
def py_slot_wrapper_arity_error(owner, name, given: int, minimum: int, maximum: int):
    """Raise CPython's TypeError for slot wrapper ``owner.name`` (static C
    strings) taking ``minimum`` to ``maximum`` arguments after the receiver,
    called with ``given``; -1 means without a receiver. Returns NULL.

    wrap_binaryfunc and its siblings check the count themselves:
    "expected 1 argument, got 0", "expected 0 arguments, got 1",
    "expected 1 or 2 arguments, got 3" (pow), "__setitem__ expected 2
    arguments, got 1", and wrapperdescr_call "descriptor '__add__' of 'int'
    object needs an argument".
    """
    if given < 0:
        text = _sig_cat(_sig_lit(cstr("descriptor '")), _sig_lit(name))
        text = _sig_cat(text, _sig_lit(cstr("' of '")))
        text = _sig_cat(text, _sig_lit(owner))
        return _sig_raise_text(_sig_cat(text, _sig_lit(cstr("' object needs an argument"))))
    text = _sig_lit(cstr("expected "))
    if minimum != maximum:
        text = _sig_cat(text, _sig_int(minimum))
        text = _sig_cat(text, _sig_lit(cstr(" or ")))
    elif maximum == 2:
        text = _sig_cat(_sig_cat(_sig_lit(name), _sig_lit(cstr(" "))), text)
    text = _sig_cat(text, _member_count(maximum, cstr("argument")))
    text = _sig_cat(text, _sig_lit(cstr(", got ")))
    return _sig_raise_text(_sig_cat(text, _sig_int(given)))


def _published_owner_text(fn):
    """NEW name of the module of a published builtin function, as a message
    writes it: NULL for a function of builtins."""
    module = py_obj_getattr(fn, cstr("__module__"))
    text = null() if ptr_is_null(module) else py_str_utf8(py_str_payload(module))
    if ptr_is_null(text) != 0:
        if ptr_is_null(module) == 0:
            py_decref(module)
        else:
            py_clear_exception()
        return null()
    if strcmp(text, cstr("builtins")) == 0:
        py_decref(module)
        return null()
    return module


def _member_positional_error(owner_text, name, given: int, minimum: int, maximum: int):
    if maximum == 0:
        return _sig_raise_text(_member_described(owner_text, name,
            _sig_cat(_sig_lit(cstr("takes no arguments")), _member_given(given))))
    if minimum == 1 and maximum == 1:
        return _sig_raise_text(_member_described(owner_text, name,
            _sig_cat(_sig_lit(cstr("takes exactly one argument")), _member_given(given))))
    if ptr_is_null(owner_text) == 0:
        py_decref(owner_text)
    bound: int = maximum
    text = _sig_cat(_sig_lit(name), _sig_lit(cstr(" expected ")))
    if given < minimum:
        bound = minimum
        if minimum != maximum:
            text = _sig_cat(text, _sig_lit(cstr("at least ")))
    elif minimum != maximum:
        text = _sig_cat(text, _sig_lit(cstr("at most ")))
    text = _sig_cat(text, _member_count(bound, cstr("argument")))
    text = _sig_cat(text, _sig_lit(cstr(", got ")))
    return _sig_raise_text(_sig_cat(text, _sig_int(given)))


def _member_no_keywords(owner_text, name):
    return _sig_raise_text(_member_described(owner_text, name, _sig_lit(cstr("takes no keyword arguments"))))


def _member_keyword_capable(kinds, names, key, n: int, first: int) -> int:
    """Whether ``key`` names a formal from ``first`` on that a keyword can bind."""
    index: int = first
    while index < n:
        kind: int = _sig_kind(kinds, index)
        if kind == 0 or kind == 2:
            formal = py_tuple_get(names, index)
            if ptr_is_null(formal) == 0:
                equal: int = py_str_eq(formal, py_str_payload(key))
                py_decref(formal)
                if equal != 0:
                    return 1
        index = index + 1
    return 0


def _member_keywords_error(name, names, kinds, has_defaults, n: int, given: int, kwargs,
                           nkwargs: int, npos: int, nposonly: int, nrequired: int, nkwonly: int, first: int):
    """_PyArg_UnpackKeywords' TypeError for ``name()``, whose own formals begin
    at ``first``, checked in its order."""
    prefix = _sig_cat(_sig_lit(name), _sig_lit(cstr("() ")))
    maximum: int = npos + nkwonly
    if given + nkwargs > maximum:
        tail = _sig_lit(cstr("takes at most "))
        noun = cstr("argument")
        if given == 0:
            noun = cstr("keyword argument")
        tail = _sig_cat(tail, _member_count(maximum, noun))
        return _sig_raise_text(_sig_cat(prefix, _sig_cat(tail, _member_given(given + nkwargs))))
    if given > npos:
        if npos == 0:
            return _sig_raise_text(_sig_cat(prefix, _sig_lit(cstr("takes no positional arguments"))))
        tail = _sig_lit(cstr("takes exactly "))
        if nrequired < npos:
            tail = _sig_lit(cstr("takes at most "))
        tail = _sig_cat(tail, _member_count(npos, cstr("positional argument")))
        return _sig_raise_text(_sig_cat(prefix, _sig_cat(tail, _member_given(given))))
    minimum: int = nposonly
    if nrequired < minimum:
        minimum = nrequired
    if given < minimum:
        tail = _sig_lit(cstr("takes exactly "))
        if minimum < npos:
            tail = _sig_lit(cstr("takes at least "))
        tail = _sig_cat(tail, _member_count(minimum, cstr("positional argument")))
        return _sig_raise_text(_sig_cat(prefix, _sig_cat(tail, _member_given(given))))
    # A required keyword-capable formal that neither a position nor a
    # keyword supplied, then a formal given both ways, then an unknown key.
    index: int = first
    while index < n:
        position: int = index - first
        kind: int = _sig_kind(kinds, index)
        if (kind == 0 or kind == 2) and position >= given and _sig_has_default(has_defaults, index) == 0:
            formal = py_tuple_get(names, index)
            supplied: int = 0
            if nkwargs != 0 and ptr_is_null(formal) == 0:
                supplied = py_dict_contains(kwargs, formal)
            if supplied == 0:
                tail = _sig_cat(_sig_lit(cstr("missing required argument ")), _sig_quoted(formal))
                py_decref(formal)
                tail = _sig_cat(tail, _sig_lit(cstr(" (pos ")))
                tail = _sig_cat(tail, _sig_int(position + 1))
                return _sig_raise_text(_sig_cat(prefix, _sig_cat(tail, _sig_lit(cstr(")")))))
            py_decref(formal)
        index = index + 1
    index = first
    while index < n and nkwargs != 0:
        position = index - first
        if _sig_kind(kinds, index) == 0 and position < given:
            formal = py_tuple_get(names, index)
            if ptr_is_null(formal) == 0 and py_dict_contains(kwargs, formal) != 0:
                py_decref(prefix)
                text = _sig_cat(_sig_lit(cstr("argument for ")), _sig_lit(name))
                text = _sig_cat(text, _sig_lit(cstr("() given by name (")))
                text = _sig_cat(text, _sig_quoted(formal))
                py_decref(formal)
                text = _sig_cat(text, _sig_lit(cstr(") and position (")))
                text = _sig_cat(text, _sig_int(position + 1))
                return _sig_raise_text(_sig_cat(text, _sig_lit(cstr(")"))))
            if ptr_is_null(formal) == 0:
                py_decref(formal)
        index = index + 1
    if nkwargs != 0:
        keys = py_dict_keys(kwargs)
        count: int = 0
        if ptr_is_null(keys) == 0:
            count = py_list_len(keys)
        item: int = 0
        while item < count:
            key = py_list_get(keys, item)
            if ptr_is_null(py_str_payload(key)) != 0:
                if ptr_is_null(key) == 0:
                    py_decref(key)
                py_decref(keys)
                py_decref(prefix)
                return _func_type_error(cstr("keywords must be strings"))
            if _member_keyword_capable(kinds, names, key, n, first) == 0:
                tail = _sig_cat(_sig_lit(cstr("got an unexpected keyword argument ")), _sig_quoted(key))
                py_decref(key)
                py_decref(keys)
                return _sig_raise_text(_sig_cat(prefix, tail))
            py_decref(key)
            item = item + 1
        if ptr_is_null(keys) == 0:
            py_decref(keys)
    py_decref(prefix)
    text = _sig_cat(_sig_lit(cstr("invalid keyword argument for ")), _sig_lit(name))
    return _sig_raise_text(_sig_cat(text, _sig_lit(cstr("()"))))


def _container_keywords_rejected(fn) -> int:
    """1 with the TypeError for ``fn``, a method of the list, dict, set or
    tuple that it is bound to: "list.append() takes no keyword arguments"."""
    receiver = load_ptr(fn, 80)
    name = load_ptr(fn, 72)
    if ptr_is_null(receiver) or ptr_is_null(name) or is_tagged_int(receiver) != 0:
        return 0
    tag: int = load_i32(receiver, 8)
    if tag != PY_TYPE_LIST and tag != PY_TYPE_DICT and tag != PY_TYPE_SET and tag != PY_TYPE_TUPLE:
        return 0
    # The names that CPython gives both a slot and a method.
    both = cstr("__getitem__") if tag == PY_TYPE_LIST else cstr("__contains__")
    if load_i8(name, 0) == 95 and tag != PY_TYPE_DICT and (tag == PY_TYPE_TUPLE or strcmp(name, both) != 0):
        _slot_no_keywords(name)
    else:
        _member_no_keywords(py_obj_type_name(receiver), name)
    return 1


def _slot_no_keywords(name) -> None:
    text = _sig_cat(_sig_lit(cstr("wrapper ")), _sig_lit(name))
    _sig_raise_text(_sig_cat(text, _sig_lit(cstr("() takes no keyword arguments"))))


def _described_keywords_rejected(fn, nargs: int) -> int:
    """1 with the TypeError for ``fn``, a method that a builtin type describes
    and py_native_member_owner does not name: tuple.count, str.__len__."""
    kind: int = py_func_type_tag(fn)
    if kind != -7 and kind != -9:
        return 0
    owner = py_member_owner(fn)
    if ptr_is_null(owner) != 0:
        return 0
    if nargs < 1:
        return _member_called_unbound(fn)
    if kind == -7:
        _slot_no_keywords(load_ptr(fn, 72))
    else:
        _member_no_keywords(_sig_lit(load_ptr(owner, PYCLASSOBJECT_NAME_OFFSET)), load_ptr(fn, 72))
    return 1


def _member_keywords_rejected(fn, nargs: int) -> int:
    """Raise "str.find() takes no keyword arguments" (or the unbound
    message) when ``fn``, or the method a bound wrapper ``fn`` holds, is a
    signature-less native type member called with ``nargs`` positional
    arguments; 1 when raised, else 0."""
    original = py_bound_method_function(fn)
    if ptr_is_null(original) == 0:
        owner = py_native_member_owner(original)
        name = load_ptr(original, 72)
        raised: int = 0
        if ptr_is_null(owner) == 0 and ptr_is_null(name) == 0:
            _member_no_keywords(_member_owner_text(owner, fn), name)
            raised = 1
        elif ptr_is_null(owner) != 0:
            raised = _described_keywords_rejected(original, 1)
        py_decref(original)
        return raised
    if _container_keywords_rejected(fn) != 0:
        return 1
    owner = py_native_member_owner(fn)
    name = load_ptr(fn, 72)
    if ptr_is_null(name):
        return 0
    if ptr_is_null(owner):
        return _described_keywords_rejected(fn, nargs)
    if nargs < 1 and py_native_member_is_static(fn) == 0:
        _member_unbound(owner, name)
    else:
        _member_no_keywords(_sig_lit(owner), name)
    return 1


def _member_signature_error(fn, sig, nargs: int, kwargs, bound) -> int:
    """Raise the argument TypeError (CPython's wording) of a native type's
    member or of a published builtin function, which has no receiver, for ``nargs`` positional arguments, the receiver first, and ``kwargs``
    that did not bind to ``sig``; ``bound`` is the bound method object the
    call came through, or NULL. 1 when raised; 0 for any other function and
    for a variadic signature, which keeps the generic diagnostic.
    """
    owner = py_native_member_owner(fn)
    # PY_FLAG_FUNC_BUILTIN
    published: int = 1 if ptr_is_null(owner) and (load_i32(fn, 12) & 536870912) != 0 else 0
    if ptr_is_null(owner) and published == 0:
        return 0
    name = load_ptr(fn, 72)
    if ptr_is_null(name):
        return 0
    names = py_tuple_get(sig, 1)
    kinds = py_tuple_get(sig, 2)
    has_defaults = py_tuple_get(sig, 3)
    if ptr_is_null(names) or ptr_is_null(kinds) or ptr_is_null(has_defaults):
        _cleanup_signature_parts(names, kinds, has_defaults, null())
        return 0
    n: int = py_tuple_len(names)
    npos: int = 0
    nposonly: int = 0
    nrequired: int = 0
    nkeyword: int = 0
    nkwonly: int = 0
    variadic: int = 0
    # A staticmethod has no receiver: its first formal counts too.
    first: int = 0 if published != 0 or py_native_member_is_static(fn) != 0 else 1
    index: int = first
    while index < n:
        kind: int = _sig_kind(kinds, index)
        if kind == 3 or kind == 4:
            variadic = 1
        elif kind == 2:
            nkeyword = nkeyword + 1
            nkwonly = nkwonly + 1
        else:
            npos = npos + 1
            if kind == 1:
                nposonly = nposonly + 1
            else:
                nkeyword = nkeyword + 1
            if _sig_has_default(has_defaults, index) == 0:
                nrequired = nrequired + 1
        index = index + 1
    if variadic != 0:
        _cleanup_signature_parts(names, kinds, has_defaults, null())
        return 0
    nkwargs: int = 0
    if _kwargs_empty(kwargs) == 0:
        nkwargs = py_dict_len(kwargs)
    given: int = nargs - first
    if published != 0 and nkeyword == 0:
        if nkwargs != 0:
            _member_no_keywords(_published_owner_text(fn), name)
        else:
            _member_positional_error(_published_owner_text(fn), name, given, nrequired, npos)
    elif published == 0 and py_native_member_is_slot(fn) != 0:
        if given >= 0 and nkwargs != 0:
            text = _sig_cat(_sig_lit(cstr("wrapper ")), _sig_lit(name))
            _sig_raise_text(_sig_cat(text, _sig_lit(cstr("() takes no keyword arguments"))))
        else:
            py_slot_wrapper_arity_error(owner, name, given, nrequired, npos)
    elif given < 0:
        _member_unbound(owner, name)
    elif nkeyword == 0 and nkwargs != 0:
        _member_no_keywords(_member_owner_text(owner, bound), name)
    elif nkeyword == 0:
        _member_positional_error(_member_owner_text(owner, bound), name, given, nrequired, npos)
    else:
        _member_keywords_error(name, names, kinds, has_defaults, n, given, kwargs,
                               nkwargs, npos, nposonly, nrequired, nkwonly, first)
    _cleanup_signature_parts(names, kinds, has_defaults, null())
    return 1


def _signature_error(fn, sig, nargs: int, kwargs):
    # Bound wrappers bind a signature with self removed, but CPython diagnoses
    # the original function with self counted. Read its live identity and
    # signature only on failure; never snapshot mutable diagnostic metadata.
    slots = stack_alloc(24)
    tokens = stack_alloc(24)
    handles = stack_alloc(24)
    count: int = _signature_diagnostic_open(slots, tokens, handles)
    if count != 3:
        _func_runtime_error_if_unset(cstr("function binding diagnostic"), cstr("diagnostic root registration failed"))
        _signature_diagnostic_close(slots, tokens, handles, count)
        return null()
    # Immediate publication precedes the first parking lease acquisition.
    store_ptr(slots, 0, py_bound_method_function(fn))
    if ptr_is_null(load_ptr(slots, 0)) == 0:
        if _signature_diagnostic_adopt(slots, tokens) != 0 or _signature_diagnostic_copy_signature(slots, tokens) != 0:
            _func_runtime_error_if_unset(cstr("function binding diagnostic"), cstr("diagnostic source lease failed"))
        elif _signature_valid(load_ptr(slots, 8)) != 0:
            if _member_signature_error(load_ptr(slots, 0), load_ptr(slots, 8), nargs + 1, kwargs, fn) == 0:
                _signature_error_unbound(load_ptr(slots, 0), load_ptr(slots, 8), nargs + 1, kwargs)
        else:
            _signature_error_unbound(fn, sig, nargs, kwargs)
    else:
        _signature_error_unbound(fn, sig, nargs, kwargs)
    _signature_diagnostic_close(slots, tokens, handles, count)
    return null()


def _signature_error_unbound(fn, sig, nargs: int, kwargs):
    """Raise the TypeError CPython gives when ``nargs`` positional arguments
    and ``kwargs`` do not bind to ``sig``, checked in CPython's order: keyword problems, too many
    positional arguments, missing positional, missing keyword-only.
    """
    if _member_signature_error(fn, sig, nargs, kwargs, null()) != 0:
        return null()
    names = py_tuple_get(sig, 1)
    kinds = py_tuple_get(sig, 2)
    has_defaults = py_tuple_get(sig, 3)
    if ptr_is_null(names) or ptr_is_null(kinds) or ptr_is_null(has_defaults):
        _cleanup_signature_parts(names, kinds, has_defaults, null())
        return _func_type_error(cstr("function argument binding failed"))
    n: int = py_tuple_len(names)
    has_varargs: int = 0
    has_varkw: int = 0
    npos: int = 0
    nrequired_pos: int = 0
    nkwonly_given: int = 0
    i: int = 0
    while i < n:
        kind: int = _sig_kind(kinds, i)
        if kind == 3:
            has_varargs = 1
        elif kind == 4:
            has_varkw = 1
        elif kind == 0 or kind == 1:
            npos = npos + 1
            if _sig_has_default(has_defaults, i) == 0:
                nrequired_pos = nrequired_pos + 1
        i = i + 1
    result = null()
    kw_keys = null()
    if _kwargs_empty(kwargs) == 0:
        kw_keys = py_dict_keys(kwargs)
    # 1. keyword problems, in keyword order.
    if ptr_is_null(kw_keys) == 0:
        posonly_as_kw = py_list_new(0)
        k: int = 0
        nkw: int = py_list_len(kw_keys)
        while k < nkw and ptr_is_null(result):
            key = py_list_get(kw_keys, k)
            if ptr_is_null(py_str_payload(key)) != 0:
                if ptr_is_null(key) == 0:
                    py_decref(key)
                py_decref(posonly_as_kw)
                py_decref(kw_keys)
                _cleanup_signature_parts(names, kinds, has_defaults, null())
                return _func_type_error(cstr("keywords must be strings"))
            match: int = -1
            match_kind: int = -1
            j: int = 0
            while j < n and match < 0:
                formal = py_tuple_get(names, j)
                if ptr_is_null(formal) == 0:
                    if py_str_eq(formal, py_str_payload(key)) != 0:
                        match = j
                        match_kind = _sig_kind(kinds, j)
                    py_decref(formal)
                j = j + 1
            if match < 0 or match_kind == 3 or match_kind == 4:
                if has_varkw == 0:
                    tail = _sig_lit(cstr("got an unexpected keyword argument "))
                    result = _sig_raise(fn, _sig_cat(tail, _sig_quoted(key)))
                    py_decref(key)
                    py_decref(posonly_as_kw)
                    py_decref(kw_keys)
                    _cleanup_signature_parts(names, kinds, has_defaults, null())
                    return result
            elif match_kind == 1:
                if has_varkw == 0:
                    py_list_append(posonly_as_kw, key)
            elif match_kind == 0 and match < nargs:
                tail = _sig_lit(cstr("got multiple values for argument "))
                result = _sig_raise(fn, _sig_cat(tail, _sig_quoted(key)))
                py_decref(key)
                py_decref(posonly_as_kw)
                py_decref(kw_keys)
                _cleanup_signature_parts(names, kinds, has_defaults, null())
                return result
            elif match_kind == 2:
                nkwonly_given = nkwonly_given + 1
            py_decref(key)
            k = k + 1
        if py_list_len(posonly_as_kw) > 0:
            tail = _sig_lit(
                cstr("got some positional-only arguments passed as keyword arguments: ")
            )
            quoted = py_list_new(0)
            q: int = 0
            while q < py_list_len(posonly_as_kw):
                item = py_list_get(posonly_as_kw, q)
                py_list_append(quoted, item)
                py_decref(item)
                q = q + 1
            listing = _sig_lit(cstr(""))
            q = 0
            while q < py_list_len(quoted):
                if q > 0:
                    listing = _sig_cat(listing, _sig_lit(cstr(", ")))
                item = py_list_get(quoted, q)
                listing = _sig_cat(listing, _sig_quoted(item))
                py_decref(item)
                q = q + 1
            py_decref(quoted)
            py_decref(posonly_as_kw)
            py_decref(kw_keys)
            _cleanup_signature_parts(names, kinds, has_defaults, null())
            return _sig_raise(fn, _sig_cat(tail, listing))
        py_decref(posonly_as_kw)
    # 2. too many positional arguments.
    if has_varargs == 0 and nargs > npos:
        tail = _sig_lit(cstr("takes "))
        if nrequired_pos == npos:
            tail = _sig_cat(tail, _sig_int(npos))
        else:
            tail = _sig_cat(tail, _sig_lit(cstr("from ")))
            tail = _sig_cat(tail, _sig_int(nrequired_pos))
            tail = _sig_cat(tail, _sig_lit(cstr(" to ")))
            tail = _sig_cat(tail, _sig_int(npos))
        if npos == 1 and nrequired_pos == npos:
            tail = _sig_cat(tail, _sig_lit(cstr(" positional argument but ")))
        else:
            tail = _sig_cat(tail, _sig_lit(cstr(" positional arguments but ")))
        tail = _sig_cat(tail, _sig_int(nargs))
        if nkwonly_given != 0:
            if nargs == 1:
                tail = _sig_cat(tail, _sig_lit(cstr(" positional argument (and ")))
            else:
                tail = _sig_cat(tail, _sig_lit(cstr(" positional arguments (and ")))
            tail = _sig_cat(tail, _sig_int(nkwonly_given))
            if nkwonly_given == 1:
                tail = _sig_cat(tail, _sig_lit(cstr(" keyword-only argument) were given")))
            else:
                tail = _sig_cat(tail, _sig_lit(cstr(" keyword-only arguments) were given")))
        elif nargs == 1:
            tail = _sig_cat(tail, _sig_lit(cstr(" was given")))
        else:
            tail = _sig_cat(tail, _sig_lit(cstr(" were given")))
        if ptr_is_null(kw_keys) == 0:
            py_decref(kw_keys)
        _cleanup_signature_parts(names, kinds, has_defaults, null())
        return _sig_raise(fn, tail)
    # 3./4. missing positional, then missing keyword-only.
    pass_kind: int = 0
    while pass_kind < 2:
        missing = py_list_new(0)
        i = 0
        while i < n:
            kind = _sig_kind(kinds, i)
            wanted: int = 0
            if pass_kind == 0 and (kind == 0 or kind == 1) and i >= nargs:
                wanted = 1
            if pass_kind == 1 and kind == 2:
                wanted = 1
            if wanted != 0 and _sig_has_default(has_defaults, i) == 0:
                formal = py_tuple_get(names, i)
                supplied: int = 0
                if ptr_is_null(kwargs) == 0 and ptr_is_null(kw_keys) == 0 and kind != 1:
                    supplied = py_dict_contains(kwargs, formal)
                if supplied == 0:
                    py_list_append(missing, formal)
                py_decref(formal)
            i = i + 1
        count: int = py_list_len(missing)
        if count > 0 and pass_kind == 0 and nargs == 0 and _member_called_unbound(fn) != 0:
            py_decref(missing)
            if ptr_is_null(kw_keys) == 0:
                py_decref(kw_keys)
            _cleanup_signature_parts(names, kinds, has_defaults, null())
            return null()
        if count > 0:
            tail = _sig_lit(cstr("missing "))
            tail = _sig_cat(tail, _sig_int(count))
            if pass_kind == 0:
                tail = _sig_cat(tail, _sig_lit(cstr(" required positional argument")))
            else:
                tail = _sig_cat(tail, _sig_lit(cstr(" required keyword-only argument")))
            if count > 1:
                tail = _sig_cat(tail, _sig_lit(cstr("s")))
            tail = _sig_cat(tail, _sig_lit(cstr(": ")))
            tail = _sig_cat(tail, _sig_name_list(missing))
            py_decref(missing)
            if ptr_is_null(kw_keys) == 0:
                py_decref(kw_keys)
            _cleanup_signature_parts(names, kinds, has_defaults, null())
            return _sig_raise(fn, tail)
        py_decref(missing)
        pass_kind = pass_kind + 1
    if ptr_is_null(kw_keys) == 0:
        py_decref(kw_keys)
    _cleanup_signature_parts(names, kinds, has_defaults, null())
    return _func_type_error(cstr("function arguments do not match its signature"))


def _cleanup_signature_parts(names, kinds, has_defaults, defaults) -> None:
    if ptr_is_null(names) == 0:
        py_decref(names)
    if ptr_is_null(kinds) == 0:
        py_decref(kinds)
    if ptr_is_null(has_defaults) == 0:
        py_decref(has_defaults)
    if ptr_is_null(defaults) == 0:
        py_decref(defaults)


def _signature_default_kind(flag) -> int:
    # Ordinary signatures keep bool flags. Only the explicitly synthesized
    # dataclass signature uses integer 2 to denote a captured factory.
    if ptr_eq(flag, global_load_ptr("py_True")) != 0:
        return 1
    if ptr_eq(flag, global_load_ptr("py_False")) != 0:
        return 0
    if is_tagged_int(flag) != 0:
        return py_int_value_i64(flag)
    if ptr_is_null(flag) == 0 and load_i32(flag, 8) == PY_TYPE_INT:
        return py_int_value_i64(flag)
    return 1 if py_obj_truthy(flag) != 0 else 0


def _factory_binding_root(slots, offset: int, value) -> None:
    pcc_gc_store_root(ptr_add(slots, offset), value)


def _bind_dataclass_factory(factory, bound, remaining, names, kinds, has_defaults, defaults, name, kind_obj, has_default_obj):
    # Binding now has an arbitrary application callback. Root every
    # suspended binding owner, including products of earlier factories and the
    # current name/flag temporaries. The surrounding call owns fn/args.
    # Reuse its eleven-slot trace map; this introduces no object/record layout.
    slots = stack_alloc(88)
    memset(slots, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_native_callable_result_frame_map"), slots)
    _factory_binding_root(slots, 8, factory)
    _factory_binding_root(slots, 16, bound)
    _factory_binding_root(slots, 24, remaining)
    _factory_binding_root(slots, 32, names)
    _factory_binding_root(slots, 40, kinds)
    _factory_binding_root(slots, 48, has_defaults)
    _factory_binding_root(slots, 56, defaults)
    _factory_binding_root(slots, 64, name)
    _factory_binding_root(slots, 72, kind_obj)
    _factory_binding_root(slots, 80, has_default_obj)
    result = _factory_product(load_ptr(slots, 8))
    pcc_gc_store_root(slots, result)
    py_decref(result)
    offset: int = 80
    while offset >= 8:
        _func_clear_call_root(slots, offset)
        offset = offset - 8
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(slots)


def _bind_signature(sig, args_tuple, kwargs, fn):
    names = py_tuple_get(sig, 1)
    kinds = py_tuple_get(sig, 2)
    has_defaults = py_tuple_get(sig, 3)
    defaults = py_tuple_get(sig, 4)
    if (
        ptr_is_null(names)
        or ptr_is_null(kinds)
        or ptr_is_null(has_defaults)
        or ptr_is_null(defaults)
    ):
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return null()

    nformals: int = py_tuple_len(names)
    kinds_len: int = py_tuple_len(kinds)
    has_defaults_len: int = py_tuple_len(has_defaults)
    defaults_len: int = py_tuple_len(defaults)
    if kinds_len != nformals:
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _func_type_error(cstr("invalid native function signature"))
    if has_defaults_len != nformals:
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _func_type_error(cstr("invalid native function signature"))
    if defaults_len != nformals:
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _func_type_error(cstr("invalid native function signature"))

    args = args_tuple
    made_args: int = 0
    if _is_none_or_null(args) != 0:
        args = py_tuple_new(0)
        made_args = 1
    if _is_tuple(args) == 0:
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _func_type_error(cstr("native function args must be a tuple"))

    nargs: int = py_tuple_len(args)
    if py_call_validate_kwargs(kwargs) != 0:
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return null()

    # Only a **kwargs formal keeps the keywords no other formal took; it
    # receives a copy with those removed. Without one, binding reads the
    # call's own mapping and counts the keywords it took: a count short of
    # the mapping's size is an unexpected keyword. Copying, deleting from
    # and freeing a dict was about a third of a keyword method call. A
    # dataclass default factory runs application code in the middle of
    # binding, so that signature also binds from a private copy.
    copy_kwargs: int = 0
    scan: int = 0
    while scan < nformals:
        scan_kind = _tuple_borrow_known(kinds, scan)
        if ptr_is_null(scan_kind) == 0 and py_int_value_i64(scan_kind) == 4:
            copy_kwargs = 1
        scan_default = _tuple_borrow_known(has_defaults, scan)
        if ptr_is_null(scan_default) == 0 and py_int_value_i64(scan_default) == 2:
            copy_kwargs = 1
        scan = scan + 1
    if copy_kwargs != 0:
        remaining = py_call_merge_kwargs(null(), kwargs)
    else:
        remaining = kwargs
        py_incref(remaining)
    if ptr_is_null(remaining):
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return null()
    taken: int = 0

    bound = py_tuple_new(nformals)
    if ptr_is_null(bound):
        py_decref(remaining)
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return null()

    pos_index: int = 0
    saw_varkw: int = 0
    i: int = 0
    while i < nformals:
        name = py_tuple_get(names, i)
        kind_obj = py_tuple_get(kinds, i)
        has_default_obj = py_tuple_get(has_defaults, i)
        default_obj = py_tuple_get(defaults, i)
        if (
            ptr_is_null(name)
            or ptr_is_null(kind_obj)
            or ptr_is_null(has_default_obj)
            or ptr_is_null(default_obj)
        ):
            if ptr_is_null(name) == 0:
                py_decref(name)
            if ptr_is_null(kind_obj) == 0:
                py_decref(kind_obj)
            if ptr_is_null(has_default_obj) == 0:
                py_decref(has_default_obj)
            if ptr_is_null(default_obj) == 0:
                py_decref(default_obj)
            py_decref(bound)
            py_decref(remaining)
            if made_args != 0:
                py_decref(args)
            _cleanup_signature_parts(names, kinds, has_defaults, defaults)
            return null()

        kind: int = py_int_value_i64(kind_obj)
        has_default: int = _signature_default_kind(has_default_obj)

        if kind == 3:  # PCC_FUNC_KIND_VARARGS
            varargs = _copy_varargs(args, pos_index, nargs)
            if ptr_is_null(varargs):
                py_decref(name)
                py_decref(kind_obj)
                py_decref(has_default_obj)
                py_decref(default_obj)
                py_decref(bound)
                py_decref(remaining)
                if made_args != 0:
                    py_decref(args)
                _cleanup_signature_parts(names, kinds, has_defaults, defaults)
                return null()
            py_tuple_set_item(bound, i, varargs)
            py_decref(varargs)
            pos_index = nargs
            py_decref(name)
            py_decref(kind_obj)
            py_decref(has_default_obj)
            py_decref(default_obj)
            i = i + 1
            continue

        if kind == 4:  # PCC_FUNC_KIND_VARKW
            py_tuple_set_item(bound, i, remaining)
            saw_varkw = 1
            py_decref(name)
            py_decref(kind_obj)
            py_decref(has_default_obj)
            py_decref(default_obj)
            i = i + 1
            continue

        if kind != 2 and pos_index < nargs:  # PCC_FUNC_KIND_KW_ONLY
            if (
                kind != 1  # PCC_FUNC_KIND_POS_ONLY
                and py_dict_contains(remaining, name) != 0
            ):
                py_decref(name)
                py_decref(kind_obj)
                py_decref(has_default_obj)
                py_decref(default_obj)
                py_decref(bound)
                py_decref(remaining)
                if made_args != 0:
                    py_decref(args)
                _cleanup_signature_parts(names, kinds, has_defaults, defaults)
                return _signature_error(fn, sig, nargs, kwargs)
            item = py_tuple_get(args, pos_index)
            pos_index = pos_index + 1
            if ptr_is_null(item):
                py_decref(name)
                py_decref(kind_obj)
                py_decref(has_default_obj)
                py_decref(default_obj)
                py_decref(bound)
                py_decref(remaining)
                if made_args != 0:
                    py_decref(args)
                _cleanup_signature_parts(names, kinds, has_defaults, defaults)
                return null()
            py_tuple_set_item(bound, i, item)
            py_decref(item)
            py_decref(name)
            py_decref(kind_obj)
            py_decref(has_default_obj)
            py_decref(default_obj)
            i = i + 1
            continue

        if kind != 1 and py_dict_contains(remaining, name) != 0:
            item2 = py_dict_get(remaining, name)
            if copy_kwargs != 0:
                py_dict_del(remaining, name)
            else:
                taken = taken + 1
            if ptr_is_null(item2):
                py_decref(name)
                py_decref(kind_obj)
                py_decref(has_default_obj)
                py_decref(default_obj)
                py_decref(bound)
                py_decref(remaining)
                if made_args != 0:
                    py_decref(args)
                _cleanup_signature_parts(names, kinds, has_defaults, defaults)
                return null()
            py_tuple_set_item(bound, i, item2)
            py_decref(item2)
            py_decref(name)
            py_decref(kind_obj)
            py_decref(has_default_obj)
            py_decref(default_obj)
            i = i + 1
            continue

        if has_default != 0:
            if has_default == 2:
                item3 = _bind_dataclass_factory(default_obj, bound, remaining, names, kinds, has_defaults, defaults, name, kind_obj, has_default_obj)
                if ptr_is_null(item3):
                    py_decref(name)
                    py_decref(kind_obj)
                    py_decref(has_default_obj)
                    py_decref(default_obj)
                    py_decref(bound)
                    py_decref(remaining)
                    if made_args != 0:
                        py_decref(args)
                    _cleanup_signature_parts(names, kinds, has_defaults, defaults)
                    return null()
                py_tuple_set_item(bound, i, item3)
                py_decref(item3)
            else:
                py_tuple_set_item(bound, i, default_obj)
            py_decref(name)
            py_decref(kind_obj)
            py_decref(has_default_obj)
            py_decref(default_obj)
            i = i + 1
            continue

        py_decref(name)
        py_decref(kind_obj)
        py_decref(has_default_obj)
        py_decref(default_obj)
        py_decref(bound)
        py_decref(remaining)
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _signature_error(fn, sig, nargs, kwargs)

    if pos_index < nargs:
        py_decref(bound)
        py_decref(remaining)
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _signature_error(fn, sig, nargs, kwargs)

    if saw_varkw == 0 and py_dict_len(remaining) != taken:
        py_decref(bound)
        py_decref(remaining)
        if made_args != 0:
            py_decref(args)
        _cleanup_signature_parts(names, kinds, has_defaults, defaults)
        return _signature_error(fn, sig, nargs, kwargs)

    py_decref(remaining)
    if made_args != 0:
        py_decref(args)
    _cleanup_signature_parts(names, kinds, has_defaults, defaults)
    return bound


def _bind_signature_no_kwargs(sig, args_tuple, fn):
    # Fast path for the dominant native-call shape: positional args only.
    # It mirrors _bind_signature but avoids constructing an empty kwargs dict
    # and reads validated tuple slots as borrowed values.
    names = _tuple_borrow_known(sig, 1)
    kinds = _tuple_borrow_known(sig, 2)
    has_defaults = _tuple_borrow_known(sig, 3)
    defaults = _tuple_borrow_known(sig, 4)
    if (
        ptr_is_null(names)
        or ptr_is_null(kinds)
        or ptr_is_null(has_defaults)
        or ptr_is_null(defaults)
    ):
        if ptr_is_null(names):
            return _signature_runtime_error_if_unset(
                fn, cstr("native function signature names tuple is NULL")
            )
        if ptr_is_null(kinds):
            return _signature_runtime_error_if_unset(
                fn, cstr("native function signature kinds tuple is NULL")
            )
        if ptr_is_null(has_defaults):
            return _signature_runtime_error_if_unset(
                fn, cstr("native function signature default flags tuple is NULL")
            )
        return _signature_runtime_error_if_unset(
            fn, cstr("native function signature defaults tuple is NULL")
        )

    nformals: int = load_i64(names, 16)
    if load_i64(kinds, 16) != nformals:
        return _func_type_error(cstr("invalid native function signature"))
    if load_i64(has_defaults, 16) != nformals:
        return _func_type_error(cstr("invalid native function signature"))
    if load_i64(defaults, 16) != nformals:
        return _func_type_error(cstr("invalid native function signature"))

    args = args_tuple
    made_args: int = 0
    if _is_none_or_null(args) != 0:
        args = py_tuple_new(0)
        made_args = 1
    if _is_tuple(args) == 0:
        if made_args != 0:
            py_decref(args)
        return _func_type_error(cstr("native function args must be a tuple"))

    nargs: int = load_i64(args, 16)
    if nargs == nformals:
        positional_only: int = 1
        check_i: int = 0
        while check_i < nformals:
            check_kind_obj = _tuple_borrow_known(kinds, check_i)
            if ptr_is_null(check_kind_obj):
                _signature_runtime_error_if_unset(
                    fn, cstr("native function signature kind entry is NULL")
                )
                if made_args != 0:
                    py_decref(args)
                return null()
            check_kind: int = py_int_value_i64(check_kind_obj)
            if check_kind != 0 and check_kind != 1:
                positional_only = 0
            check_i = check_i + 1
        if positional_only != 0:
            if made_args == 0:
                py_incref(args)
            return args

    bound = py_tuple_new(nformals)
    if ptr_is_null(bound):
        _signature_runtime_error_if_unset(
            fn, cstr("native function bound argument tuple allocation returned NULL")
        )
        if made_args != 0:
            py_decref(args)
        return null()

    pos_index: int = 0
    i: int = 0
    while i < nformals:
        kind_obj = _tuple_borrow_known(kinds, i)
        has_default_obj = _tuple_borrow_known(has_defaults, i)
        default_obj = _tuple_borrow_known(defaults, i)
        if (
            ptr_is_null(kind_obj)
            or ptr_is_null(has_default_obj)
            or ptr_is_null(default_obj)
        ):
            if ptr_is_null(kind_obj):
                _signature_runtime_error_if_unset(
                    fn, cstr("native function signature kind entry is NULL")
                )
            elif ptr_is_null(has_default_obj):
                _signature_runtime_error_if_unset(
                    fn, cstr("native function signature default flag entry is NULL")
                )
            else:
                _signature_runtime_error_if_unset(
                    fn, cstr("native function signature default entry is NULL")
                )
            py_decref(bound)
            if made_args != 0:
                py_decref(args)
            return null()

        kind: int = py_int_value_i64(kind_obj)
        if kind == 3:  # PCC_FUNC_KIND_VARARGS
            varargs = _copy_varargs_known(args, pos_index, nargs, fn)
            if ptr_is_null(varargs):
                py_decref(bound)
                if made_args != 0:
                    py_decref(args)
                return null()
            py_tuple_set_item(bound, i, varargs)
            py_decref(varargs)
            pos_index = nargs
            i = i + 1
            continue

        if kind == 4:  # PCC_FUNC_KIND_VARKW
            empty_kwargs = py_dict_new()
            if ptr_is_null(empty_kwargs):
                _signature_runtime_error_if_unset(
                    fn, cstr("native function empty kwargs dict allocation returned NULL")
                )
                py_decref(bound)
                if made_args != 0:
                    py_decref(args)
                return null()
            py_tuple_set_item(bound, i, empty_kwargs)
            py_decref(empty_kwargs)
            i = i + 1
            continue

        if kind != 2 and pos_index < nargs:  # not KW_ONLY
            item = _tuple_borrow_known(args, pos_index)
            pos_index = pos_index + 1
            if ptr_is_null(item):
                _signature_runtime_error_if_unset(
                    fn, cstr("native function positional argument entry is NULL")
                )
                py_decref(bound)
                if made_args != 0:
                    py_decref(args)
                return null()
            py_tuple_set_item(bound, i, item)
            i = i + 1
            continue

        default_kind: int = _signature_default_kind(has_default_obj)
        if default_kind != 0:
            if default_kind == 2:
                item2 = _bind_dataclass_factory(default_obj, bound, null(), names, kinds, has_defaults, defaults, null(), kind_obj, has_default_obj)
                if ptr_is_null(item2):
                    _signature_runtime_error_if_unset(
                        fn, cstr("native function default factory binding returned NULL")
                    )
                    py_decref(bound)
                    if made_args != 0:
                        py_decref(args)
                    return null()
                py_tuple_set_item(bound, i, item2)
                py_decref(item2)
            else:
                py_tuple_set_item(bound, i, default_obj)
            i = i + 1
            continue

        py_decref(bound)
        if made_args != 0:
            py_decref(args)
        return _signature_error(fn, sig, nargs, null())

    if pos_index < nargs:
        py_decref(bound)
        if made_args != 0:
            py_decref(args)
        return _signature_error(fn, sig, nargs, null())

    if made_args != 0:
        py_decref(args)
    return bound


@c_abi_export("py_func_new_bound")
def py_func_new_bound(entry, captures_tuple, name, self_obj):
    """A NEW function of the runtime's own: a method bound to ``self_obj``, or
    the unbound method of a builtin type when that is NULL."""
    fn = _func_new(entry, captures_tuple, name, self_obj)
    if ptr_is_null(fn) == 0 and ptr_is_null(self_obj) != 0:
        atomic_rmw_i32("or", fn, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_FUNC_NATIVE_MEMBER, "relaxed")
    return fn


def _func_new(entry, captures_tuple, name, self_obj):
    if ptr_is_null(entry):
        return null()
    fn = pcc_gc_alloc(96, PY_TYPE_FUNC, 0)
    if ptr_is_null(fn):
        return null()
    store_ptr(fn, 16, null())
    store_ptr(fn, 24, null())
    store_ptr(fn, 32, null())
    store_ptr(fn, 40, null())
    store_ptr(fn, 48, null())
    store_ptr(fn, 56, entry)
    store_ptr(fn, 72, name)
    store_ptr(fn, 80, null())
    store_ptr(fn, 88, null())
    captures = captures_tuple
    made_captures: int = 0
    if ptr_is_null(captures):
        captures = py_tuple_new(0)
        made_captures = 1
    store_ptr(fn, 64, null())
    pcc_gc_store_ptr(fn, ptr_add(fn, 64), captures)
    if ptr_is_null(self_obj) == 0:
        pcc_gc_store_ptr(fn, ptr_add(fn, 80), self_obj)
    if made_captures != 0:
        py_decref(captures)
    py_gc_track(fn)
    return fn


@c_abi_export("py_func_new_named")
def py_func_new_named(entry, captures_tuple, name):
    return _func_new(entry, captures_tuple, name, null())


@c_abi_export("py_func_new")
def py_func_new(entry, captures_tuple):
    return py_func_new_named(entry, captures_tuple, null())


@c_abi_export("pcc_func_with_signature_entry")
def _with_signature_entry(captures, args):
    """Call the function in ``captures`` with the values the binder produced."""
    return py_obj_call(_tuple_borrow_known(captures, 0), args, null())


@c_abi_export("py_func_with_signature")
def py_func_with_signature(target, signature, name):
    """NEW function that binds a call to ``signature`` as a definition would
    and passes ``target`` the bound values in order. ``name`` is static."""
    if _signature_valid(signature) == 0:
        py_runtime_error_if_unset(cstr("function construction"), cstr("invalid signature"))
        return null()
    inner = py_tuple_new(1)
    if ptr_is_null(inner) != 0:
        return null()
    py_tuple_set_item(inner, 0, target)
    captures = py_tuple_new(2)
    if ptr_is_null(captures) != 0:
        py_decref(inner)
        return null()
    py_tuple_set_item(captures, 0, inner)
    py_tuple_set_item(captures, 1, signature)
    py_decref(inner)
    made = py_func_new_named(function_addr("pcc_func_with_signature_entry"), captures, name)
    py_decref(captures)
    if ptr_is_null(made) == 0 and py_func_attach_code_metadata(made, signature, name) != 0:
        py_decref(made)
        return null()
    return made


@c_abi_export("py_func_slot_has_native_entry")
def py_func_slot_has_native_entry(slot, entry) -> int:
    """1 if the root ``slot`` holds an unbound function object of ``entry``.

    A caller that statically knows the native body behind a live binding asks
    this about the callable it loaded, and calls that body directly instead
    of binding a generic argument tuple. Captures are not compared: such an
    entry belongs to exactly one capture-free module-level definition.
    """
    fn = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(fn) or is_tagged_int(fn):
        return 0
    if load_i32(fn, 8) != PY_TYPE_FUNC:
        return 0
    if not ptr_eq(load_ptr(fn, 56), entry):
        return 0
    # Offset 80 is the receiver of a bound function (py_func_new_bound).
    if not ptr_is_null(load_ptr(fn, 80)):
        return 0
    return 1


@c_abi_export("py_func_set_vector_entry")
def py_func_set_vector_entry(fn, descriptor) -> None:
    """Record a compiled function's static vector-call descriptor.

    The descriptor is ``{entry(frame), arity}``; it lives in the C-API
    prefix's vectorcall word, which no collector traces and no other owner
    reads. Copies and runtime-built functions keep NULL and the tuple path.
    """
    if ptr_is_null(fn) != 0 or is_tagged_int(fn) != 0:
        return
    if load_i32(fn, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return
    store_ptr(fn, _FUNC_VECTOR_DESCRIPTOR_OFFSET, descriptor)


def _vector_finish_owned(frame, owned: int, entry_name, result):
    """Release the keyword values that ``frame`` owns after its call."""
    if ptr_is_null(result) != 0:
        # Before the releases: a finalizer must not hide a silent NULL.
        _func_runtime_error_if_unset(
            entry_name, cstr("compiled native function returned NULL without exception"))
    # The word of the captures, which nothing reads any more, roots what the
    # call left, its result or its exception, while finalizers may run.
    outcome = ptr_add(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE)
    store_ptr(outcome, 0, result)
    if ptr_is_null(result) != 0:
        py_tls_exc_swap_slot(outcome)
    index: int = 0
    while index < _VECTOR_FRAME_MAX_ARGS:
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root(ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE), null())
        index = index + 1
    py_clear_exception()
    if ptr_is_null(result) != 0:
        py_tls_exc_swap_slot(outcome)
    return result


def _vector_named_word(words, count: int, name):
    """The value of the keyword ``name`` among the slots of a call, or NULL."""
    index: int = 0
    while index < count:
        if ptr_eq(load_ptr(words, (count + index) * C_POINTER_SIZE), name) != 0:
            return load_ptr(load_ptr(words, index * C_POINTER_SIZE), 0)
        index = index + 1
    # Another module has its own object of the same name.
    index = 0
    while index < count:
        if py_str_eq(name, load_ptr(words, (count + index) * C_POINTER_SIZE)) != 0:
            return load_ptr(load_ptr(words, index * C_POINTER_SIZE), 0)
        index = index + 1
    return null()


_VECTOR_REST_WORDS = 6


def _vector_rest_tuple(rest):
    """A new tuple for ``*args``: the positional values after the formals.

    ``rest`` has the call's argument tuple, or NULL and the address of its
    value slots, then the first of these values and their end. Those before
    the call's own values, the receiver and ``self``, have negative positions
    and stand at the end of the record.
    """
    args = load_ptr(rest, 0)
    sources = load_ptr(rest, C_POINTER_SIZE)
    start: int = load_i64(rest, 2 * C_POINTER_SIZE)
    count: int = load_i64(rest, 3 * C_POINTER_SIZE) - start
    if count < 0:
        count = 0
    made = py_tuple_new(count)
    index: int = 0
    while index < count and ptr_is_null(made) == 0:
        if start + index < 0:
            value = load_ptr(rest, (_VECTOR_REST_WORDS + start + index) * C_POINTER_SIZE)
        elif ptr_is_null(sources) != 0:
            value = _tuple_borrow_known(args, start + index)
        else:
            value = load_ptr(load_ptr(sources, (start + index) * C_POINTER_SIZE), 0)
        py_tuple_set_item(made, index, value)
        index = index + 1
    return made


def _vector_takes_keyword(kind) -> int:
    # PCC_FUNC_KIND_POS and PCC_FUNC_KIND_KW_ONLY.
    if ptr_eq(kind, int_to_ptr(1)) != 0 or ptr_eq(kind, int_to_ptr(5)) != 0:
        return 1
    return 0


def _vector_rest_mapping(names, kinds, given: int, arity: int, kwargs, words, count: int):
    """A new dictionary for ``**kwargs``: the keywords that no formal takes.

    NULL when one names a formal that has a positional argument, which the
    binder reports, or with an exception.
    """
    made = py_dict_new()
    if ptr_is_null(made) != 0:
        return null()
    refused: int = 0
    index: int = 0
    if ptr_is_null(words) == 0:
        while index < count:
            name = load_ptr(words, (count + index) * C_POINTER_SIZE)
            formal: int = 0
            while formal < arity:
                if _vector_takes_keyword(_tuple_borrow_known(kinds, formal)) != 0:
                    if py_str_eq(_tuple_borrow_known(names, formal), name) != 0:
                        break
                formal = formal + 1
            if formal == arity:
                py_dict_set(made, name, load_ptr(load_ptr(words, index * C_POINTER_SIZE), 0))
            elif formal < given:
                refused = 1
            index = index + 1
    elif _is_none_or_null(kwargs) == 0 and py_call_validate_kwargs(kwargs) == 0:
        py_dict_update(made, kwargs)
        while index < arity and py_dict_len(made) != 0:
            name = _tuple_borrow_known(names, index)
            if _vector_takes_keyword(_tuple_borrow_known(kinds, index)) != 0:
                if py_dict_contains(made, name) != 0:
                    if index < given:
                        refused = 1
                    py_dict_del(made, name)
            index = index + 1
    if refused != 0 or py_err_occurred() != 0:
        # The caller holds every key and value, so this frees no other object.
        py_decref(made)
        return null()
    return made


def _vector_plain_defaults(frame, captures, given: int, arity: int) -> int:
    """_vector_bind_rest for a call without keywords whose other formals all
    have a plain default: 1 with them in the frame, or 0 with those words
    empty as before. The frame borrows them, as there."""
    sig = _tuple_borrow_known(captures, 1)
    if _signature_valid(sig) == 0:
        return 0
    kinds = _tuple_borrow_known(sig, 2)
    has_defaults = _tuple_borrow_known(sig, 3)
    defaults = _tuple_borrow_known(sig, 4)
    if _is_tuple(kinds) == 0 or _is_tuple(has_defaults) == 0 or _is_tuple(defaults) == 0:
        return 0
    if (load_i64(kinds, PYTUPLEOBJECT_LEN_OFFSET) != arity or load_i64(has_defaults, PYTUPLEOBJECT_LEN_OFFSET) != arity
            or load_i64(defaults, PYTUPLEOBJECT_LEN_OFFSET) != arity):
        return 0
    marked = global_load_ptr("py_True")
    # From the last formal to the first, so that one loop reads each once: a
    # caller looks at no word of a frame that this has declined.
    index: int = arity
    while index > given:
        index = index - 1
        kind = _tuple_borrow_known(kinds, index)
        default = _tuple_borrow_known(defaults, index)
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE, default)
        if (ptr_eq(kind, int_to_ptr(7)) != 0 or ptr_eq(kind, int_to_ptr(9)) != 0 or ptr_is_null(default) != 0
                or ptr_eq(_tuple_borrow_known(has_defaults, index), marked) == 0):
            while index < arity:
                store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE, null())
                index = index + 1
            return 0
    return 1


def _factory_product(factory):
    """What a dataclass factory makes: NEW, or NULL with an exception. The
    caller owns the factory."""
    if (ptr_eq(factory, global_load_ptr("pcc_type_cls_list")) != 0
            or ptr_eq(factory, global_addr("PyList_Type")) != 0):
        return py_list_new(0)
    if (ptr_eq(factory, global_load_ptr("pcc_type_cls_dict")) != 0
            or ptr_eq(factory, global_addr("PyDict_Type")) != 0):
        return py_dict_new()
    nothing = py_tuple_new(0)
    if ptr_is_null(nothing) != 0:
        return null()
    # A factory returning a generator supplies that generator as the field
    # value. Do not synchronously drive compiler continuation roles here.
    result = py_obj_call_deferred(factory, nothing, null())
    py_decref(nothing)
    if ptr_is_null(result) != 0:
        _func_runtime_error_if_unset(
            cstr("dataclass default factory"),
            cstr("dataclass default factory returned NULL without exception"),
        )
    return result


def _vector_make_factories(frame, factories: int, given: int, arity: int, owned: int) -> int:
    """Put what the factories in the words of the mask ``factories`` make there.

    Such a word borrows its factory. What the factory makes is the word's own,
    so its bit joins the mask ``owned``, which this returns. The word of one
    that raises is empty, and the words after it still borrow.
    """
    index: int = given
    while index < arity:
        if (factories & logical_shift_left_i64(1, index)) != 0:
            word = ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE)
            store_ptr(word, 0, _factory_product(load_ptr(word, 0)))
            if ptr_is_null(load_ptr(word, 0)) != 0:
                break
            owned = owned | logical_shift_left_i64(1, index)
        index = index + 1
    return owned


def _vector_bind_rest(frame, captures, given: int, arity: int, kwargs, words, count: int, rest) -> int:
    """Fill the words of the formals that got no positional argument.

    Each takes the keyword of its name or its plain default; ``*args`` takes
    a new tuple of the values in ``rest`` and ``**kwargs`` a new dictionary.
    A default that is a dataclass factory is called last. Returns the mask of
    the words that own their value, or -1 with the exception that a factory
    raised, or without one when the call needs the binder, which reports what
    is missing or left over.

    The captures pair is written when a function is made and never replaced,
    and the caller owns the function, or the pair that it saved, until the
    call has returned. So the frame borrows a default as it borrows the inner
    captures. The value of a keyword in ``kwargs`` is owned: the callee may
    reach the mapping. ``words``, when it is not NULL, has the call's
    ``count`` keywords instead: the slots of their values, then their names.
    The caller keeps those slots as it keeps the positional ones, so they are
    borrowed too.
    """
    sig = _tuple_borrow_known(captures, 1)
    if _signature_valid(sig) == 0:
        return -1
    names = _tuple_borrow_known(sig, 1)
    kinds = _tuple_borrow_known(sig, 2)
    has_defaults = _tuple_borrow_known(sig, 3)
    defaults = _tuple_borrow_known(sig, 4)
    part: int = 1
    while part <= 4:
        values = _tuple_borrow_known(sig, part)
        if _is_tuple(values) == 0 or load_i64(values, PYTUPLEOBJECT_LEN_OFFSET) != arity:
            return -1
        part = part + 1
    keywords: int = 0
    if ptr_is_null(words) == 0:
        keywords = count
    elif _is_none_or_null(kwargs) == 0:
        if _is_dict(kwargs) == 0:
            return -1
        keywords = py_dict_len(kwargs)
    owned: int = 0
    factories: int = 0
    taken: int = 0
    complete: int = 1
    index: int = given
    while index < arity:
        word = ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE)
        kind = _tuple_borrow_known(kinds, index)
        owns: int = 0
        if ptr_eq(kind, int_to_ptr(7)) != 0:  # PCC_FUNC_KIND_VARARGS
            store_ptr(word, 0, _vector_rest_tuple(rest))
            owns = 1
        elif ptr_eq(kind, int_to_ptr(9)) != 0:  # PCC_FUNC_KIND_VARKW
            store_ptr(word, 0, _vector_rest_mapping(names, kinds, given, arity, kwargs, words, count))
            owns = 1
            taken = keywords
        elif taken < keywords and _vector_takes_keyword(kind) != 0:
            if ptr_is_null(words) == 0:
                store_ptr(word, 0, _vector_named_word(words, count, _tuple_borrow_known(names, index)))
            else:
                store_ptr(word, 0, py_dict_get(kwargs, _tuple_borrow_known(names, index)))
                owns = 1
            if ptr_is_null(load_ptr(word, 0)) == 0:
                taken = taken + 1
        if ptr_is_null(load_ptr(word, 0)) == 0:
            if owns != 0:
                owned = owned | logical_shift_left_i64(1, index)
        else:
            default_kind: int = _signature_default_kind(_tuple_borrow_known(has_defaults, index))
            if default_kind != 0:
                store_ptr(word, 0, _tuple_borrow_known(defaults, index))
            if default_kind == 2:
                factories = factories | logical_shift_left_i64(1, index)
        if ptr_is_null(load_ptr(word, 0)) != 0:
            complete = 0
            break
        index = index + 1
    if complete != 0 and taken == keywords and (keywords == 0 or py_err_occurred() == 0):
        if factories == 0:
            return owned
        owned = _vector_make_factories(frame, factories, given, arity, owned)
        if py_err_occurred() == 0:
            return owned
    # The mapping still holds every value, so these releases free nothing but
    # what the factories before one that raised have made.
    index = given
    while index < arity:
        word = ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE)
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root(word, null())
        index = index + 1
    return -1


def _enter_vector(entry, frame):
    """Run the vector body ``entry`` with its ``frame`` in the dynamic-call
    context that py_func_call_kwargs gives a plain body."""
    context: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    previous_forward: int = load_i32(global_addr("pcc_native_callable_forward_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 1)
    store_i32(global_addr("pcc_native_callable_forward_context"), 0, 1)
    result = call_ptr1(entry, frame)
    store_i32(global_addr("pcc_native_callable_forward_context"), 0, previous_forward)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, context)
    return result


def _plain_entry(method, shape: int):
    """The vector body of ``method`` whose descriptor has ``shape``: the number
    of arguments, where a call with that many positional ones has nothing to do
    but give it their words. NULL elsewhere. These
    are the questions of py_func_try_vector_call_method_roots, and whether the
    runtime takes the words of a frame that nobody registered."""
    if (ptr_is_null(method) != 0 or py_err_occurred() != 0
            or load_i32(global_addr("pcc_gc_frame_registry_inactive"), 0) == 0):
        return null()
    descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if (ptr_is_null(descriptor) != 0
            or (load_i32(method, PYOBJECTHEADER_FLAGS_OFFSET) & (
                PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0
            or load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET) != shape
            or ptr_is_null(load_ptr(method, 80)) == 0):
        return null()
    captures = load_ptr(method, 64)
    if _is_tuple(captures) == 0 or load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2:
        return null()
    return load_ptr(descriptor, _VECTOR_DESCRIPTOR_ENTRY_OFFSET)


def _call_plain(method, entry, frame):
    """Run ``entry``, _plain_entry's answer for ``method``, with ``frame``,
    which has the arguments. The class may drop the method while it runs."""
    if pcc_gc_retain_alone(method) == 0:
        py_incref(method)
    store_ptr(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE, _tuple_borrow_known(load_ptr(method, 64), 0))
    result = _enter_vector(entry, frame)
    if ptr_is_null(result) != 0:
        _func_runtime_error_if_unset(
            load_ptr(method, 72), cstr("compiled native function returned NULL without exception"))
    py_decref(method)
    return result


@c_abi_export("pcc_func_call_one")
def pcc_func_call_one(function, first, handled):
    """py_func_try_vector_call_method_roots for one word, which the caller
    holds. The function is held here."""
    frame = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(frame, 1 * C_POINTER_SIZE, first)
    entry = _plain_entry(function, 1)
    if ptr_is_null(entry) == 0:
        store_i64(handled, 0, 1)
        return _call_plain(function, entry, frame)
    py_incref(function)
    result = py_func_try_vector_call_method_roots(function, first, null(), 0, handled)
    py_decref(function)
    return result


@c_abi_export("pcc_func_call_two")
def pcc_func_call_two(function, first, second, handled):
    """pcc_func_call_one for two words."""
    frame = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(frame, 1 * C_POINTER_SIZE, first)
    store_ptr(frame, 2 * C_POINTER_SIZE, second)
    entry = _plain_entry(function, 2)
    if ptr_is_null(entry) == 0:
        store_i64(handled, 0, 1)
        return _call_plain(function, entry, frame)
    sources = stack_alloc(C_POINTER_SIZE)
    store_ptr(sources, 0, ptr_add(frame, 2 * C_POINTER_SIZE))
    py_incref(function)
    result = py_func_try_vector_call_method_roots(function, first, sources, 1, handled)
    py_decref(function)
    return result


def _call_with_defaults(method, words, given: int, handled):
    """Call ``method`` with the ``given`` values after the first of ``words``
    and the plain defaults of its other formals. 0 in ``handled``, with nothing
    called, when it has ``*args`` or ``**kwargs``, or when a formal has no such
    default."""
    store_i64(handled, 0, 0)
    descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0:
        return null()
    # As in _vector_call_bound: the formals, the keyword-only ones, the stars.
    shape: int = load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET)
    arity: int = shape & 255
    if (shape >> 16) != 0 or arity > _VECTOR_FRAME_MAX_ARGS or given > arity - (shape >> 8):
        return null()
    entry = _plain_entry(method, shape)
    if ptr_is_null(entry) != 0:
        return null()
    frame = stack_alloc(_VECTOR_FRAME_BYTES)
    # The frame borrows the defaults, and the callee can give the function others.
    captures = load_ptr(method, 64)
    py_incref(captures)
    result = null()
    if _vector_plain_defaults(frame, captures, given, arity) != 0:
        index: int = 1
        while index <= given:
            store_ptr(frame, index * C_POINTER_SIZE, load_ptr(words, index * C_POINTER_SIZE))
            index = index + 1
        store_i64(handled, 0, 1)
        result = _call_plain(method, entry, frame)
    py_decref(captures)
    return result


def _call_method_otherwise(o, name, method, frame, count: int, site):
    """``o.name(...)`` with the ``count`` values that stand in ``frame`` from
    its third word on, where ``method``, if pcc_class_method_alone had one, does
    not take exactly these and ``o`` in the second word."""
    given = ptr_add(frame, 2 * C_POINTER_SIZE)
    total: int = count + 1
    if ptr_is_null(method) != 0:
        method = pcc_class_wrapped_method_alone(o, name, site, ptr_add(frame, C_POINTER_SIZE))
        if ptr_is_null(method) == 0:
            if ptr_is_null(load_ptr(frame, C_POINTER_SIZE)) != 0:
                # A static method takes the frame that begins one word later.
                total = count
                frame = ptr_add(frame, C_POINTER_SIZE)
            entry = _plain_entry(method, total)
            if ptr_is_null(entry) == 0:
                return _call_plain(method, entry, frame)
    if ptr_is_null(method) == 0:
        handled = stack_alloc(8)
        result = _call_with_defaults(method, frame, total, handled)
        if load_i64(handled, 0) != 0:
            return result
    return pcc_call_method_by_words(o, name, given if count > 0 else null(), count, site)


@c_abi_export("py_call_method_at_0")
def py_call_method_at_0(o, name, site):
    """``o.name()`` at a site: a NEW result, or NULL when the call raised and
    pcc_call_method_by_words's 2 when the lookup did. The caller owns ``o`` and
    the arguments until this returns. pcc/proof/method_call.py."""
    frame = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(frame, 1 * C_POINTER_SIZE, o)
    method = pcc_class_method_alone(o, name, site)
    entry = _plain_entry(method, 1)
    if ptr_is_null(entry) != 0:
        return _call_method_otherwise(o, name, method, frame, 0, site)
    return _call_plain(method, entry, frame)


@c_abi_export("py_call_method_at_1")
def py_call_method_at_1(o, name, first, site):
    """``o.name(first)``, as py_call_method_at_0."""
    frame = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(frame, 1 * C_POINTER_SIZE, o)
    store_ptr(frame, 2 * C_POINTER_SIZE, first)
    method = pcc_class_method_alone(o, name, site)
    entry = _plain_entry(method, 2)
    if ptr_is_null(entry) != 0:
        return _call_method_otherwise(o, name, method, frame, 1, site)
    return _call_plain(method, entry, frame)


@c_abi_export("py_call_method_at_2")
def py_call_method_at_2(o, name, first, second, site):
    """``o.name(first, second)``, as py_call_method_at_0."""
    frame = stack_alloc(4 * C_POINTER_SIZE)
    store_ptr(frame, 1 * C_POINTER_SIZE, o)
    store_ptr(frame, 2 * C_POINTER_SIZE, first)
    store_ptr(frame, 3 * C_POINTER_SIZE, second)
    method = pcc_class_method_alone(o, name, site)
    entry = _plain_entry(method, 3)
    if ptr_is_null(entry) != 0:
        return _call_method_otherwise(o, name, method, frame, 2, site)
    return _call_plain(method, entry, frame)


@c_abi_export("py_call_method_at_3")
def py_call_method_at_3(o, name, first, second, third, site):
    """``o.name(first, second, third)``, as py_call_method_at_0."""
    frame = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(frame, 1 * C_POINTER_SIZE, o)
    store_ptr(frame, 2 * C_POINTER_SIZE, first)
    store_ptr(frame, 3 * C_POINTER_SIZE, second)
    store_ptr(frame, 4 * C_POINTER_SIZE, third)
    method = pcc_class_method_alone(o, name, site)
    entry = _plain_entry(method, 4)
    if ptr_is_null(entry) != 0:
        return _call_method_otherwise(o, name, method, frame, 3, site)
    return _call_plain(method, entry, frame)


def _vector_call_bound(method, self_obj, args, sources, n: int, kwargs, snapshot, handled_out):
    """The vector call of a call that is not exactly positional.

    It covers formals left to their defaults, keywords, functions with
    ``*args`` or ``**kwargs``, and a bound method, whose pair holds the
    function and the receiver. A bound method only forwards the context of
    its call, so its function runs as if called itself. The positional values
    are ``self_obj``, unless that is NULL, and ``n`` more: the items of the
    tuple ``args``, or what stands in the slots that ``sources`` points at. After
    those slots ``sources`` may have ``n >> 8`` keywords: the slots of their
    values, then their names. The caller has stored 0 in ``handled_out``.
    """
    words = null()
    count: int = 0
    if ptr_is_null(sources) == 0:
        count = n >> 8
        n = n & 255
        if count > 0:
            words = ptr_add(sources, n * C_POINTER_SIZE)
    function = method
    receiver = null()
    roles: int = load_i32(function, PYOBJECTHEADER_FLAGS_OFFSET)
    if (roles & (PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0:
        return null()
    if (roles & PY_FLAG_FUNC_TRANSPARENT_CALL) != 0:
        if ptr_is_null(snapshot) == 0 or pcc_is_instance_bound_method(function) == 0:
            return null()
        bound = pcc_gc_load_ptr(function, ptr_add(function, 64))
        if _is_tuple(bound) == 0 or load_i64(bound, PYTUPLEOBJECT_LEN_OFFSET) != 2:
            return null()
        bound = _tuple_borrow_known(bound, 0)
        if _is_tuple(bound) == 0 or load_i64(bound, PYTUPLEOBJECT_LEN_OFFSET) != 2:
            return null()
        function = _tuple_borrow_known(bound, 0)
        receiver = _tuple_borrow_known(bound, 1)
        if ptr_is_null(receiver) != 0 or ptr_is_null(function) != 0 or is_tagged_int(function) != 0:
            return null()
        # The pair may hold the address of a C function instead.
        if pcc_gc_pointer_is_managed(function) == 0:
            return null()
        if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
            return null()
        roles = load_i32(function, PYOBJECTHEADER_FLAGS_OFFSET)
        if (roles & (PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK
                     | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0:
            return null()
    descriptor = load_ptr(function, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0 or ptr_is_null(load_ptr(function, 80)) == 0:
        return null()
    first: int = 0
    if ptr_is_null(receiver) == 0:
        first = 1
    if ptr_is_null(self_obj) == 0:
        first = first + 1
    given: int = first + n
    # The formals, and how many of them, after the positional ones, are
    # ``*args``, keyword-only and ``**kwargs``.
    shape: int = load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET)
    arity: int = shape & 255
    stars: int = shape >> 16
    positional: int = arity - ((shape >> 8) & 255) - (stars & 1) - (stars >> 1)
    if n < 0 or arity > _VECTOR_FRAME_MAX_ARGS:
        return null()
    if given > positional:
        if (stars & 1) == 0:
            return null()
        given = positional
    context: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    # Already-bound forwarding is a separate ABI, not a positional call.
    if (context & 2) != 0:
        return null()
    captures = snapshot
    if ptr_is_null(snapshot) != 0:
        captures = pcc_gc_load_ptr(function, ptr_add(function, 64))
        if _is_tuple(captures) == 0 or load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2:
            return null()
    elif ptr_is_null(load_ptr(function, 56)) != 0 or _prepared_method_captures_valid(snapshot) == 0:
        return null()
    entry_name = load_ptr(function, 72)
    if ptr_is_null(entry_name) != 0:
        entry_name = cstr("<compiled native function>")
    frame = stack_alloc(_VECTOR_FRAME_BYTES)
    memset(frame, 0, _VECTOR_FRAME_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_vector_call_frame_map"), frame)
    store_ptr(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE, _tuple_borrow_known(captures, 0))
    if ptr_is_null(receiver) == 0 and given > 0:
        store_ptr(frame, _VECTOR_FRAME_ARGS_SLOT * C_POINTER_SIZE, receiver)
    if ptr_is_null(self_obj) == 0 and first <= given:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + first - 1) * C_POINTER_SIZE, self_obj)
    index: int = 0
    while index < n:
        if ptr_is_null(sources) != 0:
            value = _tuple_borrow_known(args, index)
        else:
            value = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)
        if ptr_is_null(value) != 0:
            pcc_gc_frame_leave(frame)
            return null()
        if first + index < given:
            store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + first + index) * C_POINTER_SIZE, value)
        index = index + 1
    owned: int = 0
    named: int = 1 if _is_none_or_null(kwargs) == 0 else 0
    filled: int = 0
    # What the frame borrows from the signature stays when somebody gives the
    # function other defaults while the call runs (py_func_set_defaults).
    # Where only ``*args`` is left, nothing comes from the signature.
    only_rest: int = 1 if stars == 1 and given + 1 == arity and named == 0 and count == 0 else 0
    held: int = 1 if given < arity and ptr_is_null(snapshot) != 0 and only_rest == 0 else 0
    if held != 0 and pcc_gc_retain_alone(captures) == 0:
        py_incref(captures)
    if given < arity and named == 0 and count == 0 and only_rest == 0:
        filled = _vector_plain_defaults(frame, captures, given, arity)
    if filled == 0 and (given < arity or named != 0 or count > 0):
        rest = stack_alloc(_VECTOR_REST_WORDS * C_POINTER_SIZE)
        store_ptr(rest, 0, args)
        store_ptr(rest, C_POINTER_SIZE, sources)
        store_i64(rest, 2 * C_POINTER_SIZE, positional - first)
        store_i64(rest, 3 * C_POINTER_SIZE, n)
        store_ptr(rest, 4 * C_POINTER_SIZE, receiver)
        store_ptr(rest, 5 * C_POINTER_SIZE, receiver if ptr_is_null(self_obj) != 0 else self_obj)
        if only_rest != 0:
            others = _vector_rest_tuple(rest)
            store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + given) * C_POINTER_SIZE, others)
            owned = logical_shift_left_i64(1, given) if ptr_is_null(others) == 0 else -1
        else:
            owned = _vector_bind_rest(frame, captures, given, arity, kwargs, words, count, rest)
        if owned < 0:
            pcc_gc_frame_leave(frame)
            if held != 0:
                py_decref(captures)
            if py_err_occurred() != 0:
                # A key is no string, its own comparison raised, or memory
                # ran out: that is the call's outcome.
                store_i64(handled_out, 0, 1)
            return null()
    store_i64(handled_out, 0, 1)
    result = _enter_vector(load_ptr(descriptor, _VECTOR_DESCRIPTOR_ENTRY_OFFSET), frame)
    if owned != 0:
        _vector_finish_owned(frame, owned, entry_name, result)
    pcc_gc_frame_leave(frame)
    if held != 0:
        py_decref(captures)
    if ptr_is_null(result) != 0:
        _func_runtime_error_if_unset(
            entry_name, cstr("compiled native function returned NULL without exception"))
    return result


@c_abi_export("py_func_try_vector_call_keywords")
def py_func_try_vector_call_keywords(function, self_obj, args, kwargs, snapshot, handled_out):
    """`py_func_try_vector_call_method` with a mapping of keywords, or NULL.

    The caller owns the mapping too, and ``snapshot`` if it has one. Nothing
    observable is done when 0 is stored; the general call then binds, or
    reports what does not fit.
    """
    store_i64(handled_out, 0, 0)
    if _is_none_or_null(kwargs) != 0 and ptr_is_null(snapshot) != 0:
        return _try_vector_tuple_call(function, self_obj, args, null(), handled_out)
    if ptr_is_null(function) != 0 or is_tagged_int(function) != 0 or py_err_occurred() != 0:
        return null()
    if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    n: int = 0
    if ptr_is_null(args) == 0:
        if _is_tuple(args) == 0:
            return null()
        n = load_i64(args, PYTUPLEOBJECT_LEN_OFFSET)
    return _vector_call_bound(function, self_obj, args, null(), n, kwargs, snapshot, handled_out)


@c_abi_export("py_func_try_vector_call_named_roots")
def py_func_try_vector_call_named_roots(function, self_obj, sources, counts: i64, snapshot, handled_out):
    """`py_func_try_vector_call_method_roots` with ``counts >> 8`` keywords.

    ``sources`` points at the slots of the ``counts & 255`` positional values
    and of the keyword values, then has the keywords' names. The caller owns
    all of them, and ``snapshot`` if it has one, until the call has returned.
    """
    store_i64(handled_out, 0, 0)
    if ptr_is_null(function) != 0 or is_tagged_int(function) != 0 or py_err_occurred() != 0:
        return null()
    if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    return _vector_call_bound(function, self_obj, null(), sources, int(counts), null(), snapshot, handled_out)


@c_abi_export("py_func_try_vector_call_method")
def py_func_try_vector_call_method(method, self_obj, args, handled_out):
    """Call a resolved method or (NULL self) positional function value.

    Stores 1 in ``handled_out`` and returns the call's result when it ran;
    stores 0 and returns NULL, with nothing observable done, otherwise. It
    runs only for a plain function (no transparent, auto-park or
    continuation-factory role, no bound receiver) whose descriptor arity is
    the positional count including any receiver, or more when the rest have
    plain defaults, or for a bound method of such a function. Binding would
    add no more than the defaults and the receiver. The caller owns method, receiver and the immutable tuple
    throughout the call. Only the tuple's elements, not the tuple, are
    visible to the entry.
    """
    return _try_vector_tuple_call(method, self_obj, args, null(), handled_out)


@c_abi_export("py_func_try_vector_call_snapshot")
def py_func_try_vector_call_snapshot(method, self_obj, args, snapshot, handled_out):
    """Use the caller's lookup-time owners for an exact positional method."""
    if ptr_is_null(snapshot) != 0 or ptr_is_null(self_obj) != 0 or py_err_occurred() != 0:
        store_i64(handled_out, 0, 0)
        return null()
    return _try_vector_tuple_call(method, self_obj, args, snapshot, handled_out)


def _try_vector_tuple_call(method, self_obj, args, snapshot, handled_out):
    store_i64(handled_out, 0, 0)
    if ptr_is_null(method) != 0 or is_tagged_int(method) != 0:
        return null()
    if load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    roles: int = load_i32(method, PYOBJECTHEADER_FLAGS_OFFSET)
    n: int = 0
    if ptr_is_null(args) == 0:
        if _is_tuple(args) == 0:
            return null()
        n = load_i64(args, PYTUPLEOBJECT_LEN_OFFSET)
    receiver_count: int = 0 if ptr_is_null(self_obj) != 0 else 1
    descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0 or (roles & (
            PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK
            | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0:
        return _vector_call_bound(method, self_obj, args, null(), n, null(), snapshot, handled_out)
    if load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET) != n + receiver_count:
        return _vector_call_bound(method, self_obj, args, null(), n, null(), snapshot, handled_out)
    if ptr_is_null(load_ptr(method, 80)) == 0:
        return null()
    if n < 0 or n > _VECTOR_FRAME_MAX_ARGS - receiver_count:
        return null()
    context: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    # Already-bound forwarding is a separate ABI, not a positional call.
    if receiver_count == 0 and (context & 2) != 0:
        return null()
    if ptr_is_null(snapshot) != 0:
        captures = pcc_gc_load_ptr(method, ptr_add(method, 64))
        if _is_tuple(captures) == 0 or load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2:
            return null()
    else:
        # Argument evaluation may have replaced the signature. Never read it
        # back from the function. Verify the saved binder would have returned
        # the same positional arguments, including the implicit receiver.
        if (context & 2) != 0 or ptr_is_null(load_ptr(method, 56)) != 0:
            return null()
        if _prepared_method_captures_valid(snapshot) == 0:
            return null()
        sig = _tuple_borrow_known(snapshot, 1)
        kinds = _tuple_borrow_known(sig, 2)
        if py_tuple_len(kinds) != n + 1:
            return null()
        i: int = 0
        while i < n:
            kind = _tuple_borrow_known(kinds, i + 1)
            if ptr_eq(kind, int_to_ptr(1)) == 0 and ptr_eq(kind, int_to_ptr(3)) == 0:
                return null()
            if ptr_is_null(_tuple_borrow_known(args, i)) != 0:
                return null()
            i = i + 1
        captures = snapshot
    store_i64(handled_out, 0, 1)
    entry_name = load_ptr(method, 72)
    frame = stack_alloc(_VECTOR_FRAME_BYTES)
    memset(frame, 0, _VECTOR_FRAME_BYTES)
    # Register the empty frame first: a helper's entry poll during the
    # copies below then sees every copied word as a root.
    pcc_gc_frame_enter(global_addr("pcc_vector_call_frame_map"), frame)
    store_ptr(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE,
              _tuple_borrow_known(captures, 0))
    store_ptr(frame, _VECTOR_FRAME_ARGS_SLOT * C_POINTER_SIZE, self_obj)
    positional = ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + receiver_count) * C_POINTER_SIZE)
    if n > 0:
        store_ptr(positional, 0, _tuple_borrow_known(args, 0))
    if n > 1:
        store_ptr(positional, C_POINTER_SIZE, _tuple_borrow_known(args, 1))
    if n > 2:
        store_ptr(positional, 2 * C_POINTER_SIZE, _tuple_borrow_known(args, 2))
    if n > 3:
        store_ptr(positional, 3 * C_POINTER_SIZE, _tuple_borrow_known(args, 3))
    if n > 4:
        store_ptr(positional, 4 * C_POINTER_SIZE, _tuple_borrow_known(args, 4))
    if n > 5:
        store_ptr(positional, 5 * C_POINTER_SIZE, _tuple_borrow_known(args, 5))
    if n > 6:
        store_ptr(positional, 6 * C_POINTER_SIZE, _tuple_borrow_known(args, 6))
    if n > 7:
        store_ptr(positional, 7 * C_POINTER_SIZE, _tuple_borrow_known(args, 7))
    result = _enter_vector(load_ptr(descriptor, _VECTOR_DESCRIPTOR_ENTRY_OFFSET), frame)
    pcc_gc_frame_leave(frame)
    if ptr_is_null(result) != 0:
        if ptr_is_null(entry_name) != 0:
            entry_name = cstr("<compiled native function>")
        _func_runtime_error_if_unset(
            entry_name,
            cstr("compiled native function returned NULL without exception")
        )
    return result


@c_abi_export("py_func_vector_tuple_entry")
def py_func_vector_tuple_entry(entry, captures, args, count: i64):
    """Enter the vector body ``entry`` with the bound argument tuple ``args``.

    The adapter of a function whose body reads a vector frame. The caller
    owns ``captures`` and ``args`` for the whole call.
    """
    n: int = int(count)
    if n < 0 or n > _VECTOR_FRAME_MAX_ARGS or py_tuple_len(args) != n:
        return _func_type_error(cstr("function argument binding failed"))
    frame = stack_alloc(_VECTOR_FRAME_BYTES)
    memset(frame, 0, _VECTOR_FRAME_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_vector_call_frame_map"), frame)
    store_ptr(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE, captures)
    index: int = 0
    while index < n:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE,
                  _tuple_borrow_known(args, index))
        index = index + 1
    result = call_ptr1(entry, frame)
    pcc_gc_frame_leave(frame)
    return result


@c_abi_export("py_func_try_vector_call_method_roots")
def py_func_try_vector_call_method_roots(method, self_obj, sources, count: i64, handled_out):
    store_i64(handled_out, 0, 0)
    if ptr_is_null(method) != 0 or is_tagged_int(method) != 0:
        return null()
    if load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    roles: int = load_i32(method, PYOBJECTHEADER_FLAGS_OFFSET)
    n: int = int(count)
    if n < 0 or n + 1 > _VECTOR_FRAME_MAX_ARGS:
        return null()
    # Without a first formal in ``self_obj`` this is a call of no arguments.
    given: int = n + 1
    if n == 0 and ptr_is_null(self_obj) != 0:
        given = 0
    descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0 or (roles & (
            PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK
            | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0:
        return _vector_call_bound(method, self_obj, null(), sources, n, null(), null(), handled_out)
    if load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET) != given:
        return _vector_call_bound(method, self_obj, null(), sources, n, null(), null(), handled_out)
    if ptr_is_null(load_ptr(method, 80)) == 0:
        return null()
    captures = pcc_gc_load_ptr(method, ptr_add(method, 64))
    if _is_tuple(captures) == 0 or load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2:
        return null()
    store_i64(handled_out, 0, 1)
    entry_name = load_ptr(method, 72)
    frame = stack_alloc(_VECTOR_FRAME_BYTES)
    memset(frame, 0, _VECTOR_FRAME_BYTES)
    # Register the empty frame first: a helper's entry poll during the
    # copies below then sees every copied word as a root.
    pcc_gc_frame_enter(global_addr("pcc_vector_call_frame_map"), frame)
    store_ptr(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE,
              _tuple_borrow_known(captures, 0))
    store_ptr(frame, _VECTOR_FRAME_ARGS_SLOT * C_POINTER_SIZE, self_obj)
    if n > 0:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 1) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 0 * C_POINTER_SIZE), 0))
    if n > 1:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 2) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 1 * C_POINTER_SIZE), 0))
    if n > 2:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 3) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 2 * C_POINTER_SIZE), 0))
    if n > 3:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 4) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 3 * C_POINTER_SIZE), 0))
    if n > 4:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 5) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 4 * C_POINTER_SIZE), 0))
    if n > 5:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 6) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 5 * C_POINTER_SIZE), 0))
    if n > 6:
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + 7) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 6 * C_POINTER_SIZE), 0))
    result = _enter_vector(load_ptr(descriptor, _VECTOR_DESCRIPTOR_ENTRY_OFFSET), frame)
    pcc_gc_frame_leave(frame)
    if ptr_is_null(result) != 0:
        if ptr_is_null(entry_name) != 0:
            entry_name = cstr("<compiled native function>")
        _func_runtime_error_if_unset(
            entry_name,
            cstr("compiled native function returned NULL without exception")
        )
    return result


def _builtin_function_cache_mutex():
    slot = global_addr("pcc_builtin_function_cache_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate):
        return null()
    installed: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if installed != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(installed)
    return candidate


def _builtin_value_finish(slots, result_offset: int):
    if ptr_is_null(load_ptr(slots, result_offset)):
        _func_keep_call_error(slots, 32)
    offset: int = 0
    while offset < 88:
        if offset != result_offset and offset != 32:
            pcc_gc_store_root(ptr_add(slots, offset), null())
        offset = offset + 8
    _func_clear_call_root(slots, 32)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, result_offset))


def _builtin_function_cache_load(slots) -> None:
    pcc_py_gc_minor_graph_lock()
    cache = pcc_gc_load_ptr(null(), global_addr("pcc_builtin_function_cache"))
    pcc_gc_store_root(ptr_add(slots, 8), cache)
    pcc_py_gc_minor_graph_unlock()


def _builtin_function_cache_get(slots) -> None:
    value = py_dict_get(pcc_gc_load_ptr(null(), ptr_add(slots, 8)),
                        pcc_gc_load_ptr(null(), slots))
    # py_dict_get returns one owner. Transfer it directly into the frame.
    store_ptr(slots, 24, value)


def _builtin_function_cache_set(slots) -> None:
    py_dict_set(pcc_gc_load_ptr(null(), ptr_add(slots, 8)),
                pcc_gc_load_ptr(null(), slots),
                pcc_gc_load_ptr(null(), ptr_add(slots, 16)))


def _builtin_function_cache_begin(slots, name):
    """Key in slot 0, cache in 8, any published value in 24; the mutex or NULL.

    Registers the cache root and creates the cache once. A NULL return has
    set an exception.
    """
    key = py_str_new(name, strlen(name))
    store_ptr(slots, 0, key)
    mutex = _builtin_function_cache_mutex()
    if ptr_is_null(key) or ptr_is_null(mutex) or pcc_mutex_lock(mutex) != 0:
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin cache initialization failed"))
        return null()
    if load_i32(global_addr("pcc_builtin_function_cache_registered"), 0) == 0:
        handle = pcc_gc_scheduler_root_register_handle(global_addr("pcc_builtin_function_cache"))
        if ptr_is_null(handle):
            pcc_mutex_unlock(mutex)
            _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin cache root registration failed"))
            return null()
        store_i32(global_addr("pcc_builtin_function_cache_registered"), 0, 1)
    _builtin_function_cache_load(slots)
    pcc_mutex_unlock(mutex)
    if ptr_is_null(load_ptr(slots, 8)):
        cache = py_dict_new()
        store_ptr(slots, 8, cache)
        if ptr_is_null(cache) or pcc_mutex_lock(mutex) != 0:
            _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin cache allocation failed"))
            return null()
        pcc_py_gc_minor_graph_lock()
        published = pcc_gc_load_ptr(null(), global_addr("pcc_builtin_function_cache"))
        if ptr_is_null(published):
            pcc_gc_store_root(global_addr("pcc_builtin_function_cache"), pcc_gc_load_ptr(null(), ptr_add(slots, 8)))
        else:
            pcc_gc_store_root(ptr_add(slots, 8), published)
        pcc_py_gc_minor_graph_unlock()
        pcc_mutex_unlock(mutex)
    if pcc_mutex_lock(mutex) != 0:
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin cache lookup lock failed"))
        return null()
    _builtin_function_cache_get(slots)
    pcc_mutex_unlock(mutex)
    return mutex


def _builtin_function_cache_publish(slots, mutex) -> None:
    """Publish slot 16 unless another thread won; slot 24 holds the winner."""
    if pcc_mutex_lock(mutex) != 0:
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin cache publication lock failed"))
        return
    _builtin_function_cache_get(slots)
    if ptr_is_null(load_ptr(slots, 24)) and py_err_occurred() == 0:
        _builtin_function_cache_set(slots)
        if py_err_occurred() == 0:
            _builtin_function_cache_get(slots)
    pcc_mutex_unlock(mutex)
    if ptr_is_null(load_ptr(slots, 24)):
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin cache publication failed"))


@c_abi_export("py_builtin_function_value")
def py_builtin_function_value(entry, name):
    if ptr_is_null(entry) or ptr_is_null(name):
        return _func_runtime_error_if_unset(cstr("builtin value"), cstr("invalid builtin function identity"))
    slots = stack_alloc(88)
    memset(slots, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_native_callable_result_frame_map"), slots)
    mutex = _builtin_function_cache_begin(slots, name)
    if ptr_is_null(mutex) or ptr_is_null(load_ptr(slots, 24)) == 0 or py_err_occurred() != 0:
        return _builtin_value_finish(slots, 24)
    captures = py_tuple_new(0)
    store_ptr(slots, 16, captures)
    if ptr_is_null(captures):
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin captures allocation failed"))
        return _builtin_value_finish(slots, 24)
    candidate = py_func_new_named(entry, pcc_gc_load_ptr(null(), ptr_add(slots, 16)), name)
    store_ptr(slots, 40, candidate)
    pcc_gc_store_root(ptr_add(slots, 16), pcc_gc_load_ptr(null(), ptr_add(slots, 40)))
    pcc_gc_store_root(ptr_add(slots, 40), null())
    if ptr_is_null(candidate):
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin function construction failed"))
        return _builtin_value_finish(slots, 24)
    _builtin_function_cache_publish(slots, mutex)
    return _builtin_value_finish(slots, 24)


@c_abi_export("py_builtin_function_publish")
def py_builtin_function_publish(candidate, name):
    """The one process-wide builtin function object named ``name`` (NEW).

    Every compiled module builds its own wrapper for a builtin it names as
    a value. The first one published becomes the builtin: its __module__ is
    'builtins' and it carries PY_FLAG_FUNC_BUILTIN, both set before any
    other thread can see it. Later candidates are left to their module, so
    ``len is len`` holds across modules.
    """
    return py_builtin_function_publish_in(candidate, cstr("builtins"), name, name)


@c_abi_export("py_builtin_function_publish_in")
def py_builtin_function_publish_in(candidate, module, name, key):
    """py_builtin_function_publish for a builtin function of ``module``
    (``sys.exit``): its __module__, cached under ``key``."""
    if (ptr_is_null(name) or ptr_is_null(module) or ptr_is_null(key)
            or ptr_is_null(_checked_func(candidate))):
        return _func_runtime_error_if_unset(cstr("builtin value"), cstr("invalid builtin function candidate"))
    slots = stack_alloc(88)
    memset(slots, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_native_callable_result_frame_map"), slots)
    pcc_gc_store_root(ptr_add(slots, 16), candidate)
    mutex = _builtin_function_cache_begin(slots, key)
    if ptr_is_null(mutex) or ptr_is_null(load_ptr(slots, 24)) == 0 or py_err_occurred() != 0:
        return _builtin_value_finish(slots, 24)
    if py_func_init_metadata_names(ptr_add(slots, 16), module, name) != 0:
        return _builtin_value_finish(slots, 24)
    token: int = pcc_gc_foreign_lease_acquire(ptr_add(slots, 16))
    if token < 0:
        _func_runtime_error_if_unset(cstr("builtin value"), cstr("builtin candidate lease failed"))
        return _builtin_value_finish(slots, 24)
    # PY_FLAG_FUNC_BUILTIN; a literal, as at every atomic flag update here.
    atomic_rmw_i32("or", load_ptr(slots, 16), 12, 536870912, "relaxed")
    if pcc_gc_foreign_lease_release(ptr_add(slots, 16), token) != 0:
        pcc_platform_abort()
        return null()
    _builtin_function_cache_publish(slots, mutex)
    return _builtin_value_finish(slots, 24)


@c_abi_export("py_builtin_abs_entry")
def py_builtin_abs_entry(captures, args):
    slots = stack_alloc(88)
    memset(slots, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_native_callable_result_frame_map"), slots)
    pcc_gc_store_root(slots, args)
    if py_tuple_len(pcc_gc_load_ptr(null(), slots)) != 1:
        _func_type_error(cstr("abs() takes exactly one argument"))
        return _builtin_value_finish(slots, 16)
    argument = py_tuple_get(pcc_gc_load_ptr(null(), slots), 0)
    store_ptr(slots, 8, argument)
    result = py_obj_abs(pcc_gc_load_ptr(null(), ptr_add(slots, 8)))
    store_ptr(slots, 16, result)
    if ptr_is_null(result):
        _func_runtime_error_if_unset(cstr("abs"), cstr("absolute result returned NULL without exception"))
    return _builtin_value_finish(slots, 16)


def _func_keep_call_error(slots, offset: int) -> None:
    if ptr_is_null(load_ptr(slots, offset)) == 0:
        return
    error = py_current_exception()
    if ptr_is_null(error):
        return
    py_incref(error)
    store_ptr(slots, offset, error)


def _func_clear_call_root(slots, offset: int) -> None:
    pcc_gc_store_root(ptr_add(slots, offset), null())


def _func_call_adopt_owned(slots, tokens, offset: int) -> int:
    # Producer stores NEW directly into its preregistered slot, then leases it.
    token: int = pcc_gc_foreign_lease_acquire(ptr_add(slots, offset))
    if token < 0:
        pcc_gc_store_root(ptr_add(slots, offset), null())
        _func_runtime_error_if_unset(cstr("function call"), cstr("returned owner lease acquisition failed"))
        return -1
    store_i64(tokens, offset, token)
    return 0


def _func_call_drop(slots, tokens, offset: int) -> None:
    slot = ptr_add(slots, offset)
    if pcc_gc_foreign_lease_release(slot, load_i64(tokens, offset)) != 0:
        pcc_platform_abort()
        return
    store_i64(tokens, offset, 0)
    pcc_gc_store_root(slot, null())


def _func_call_keep_error(slots, tokens) -> None:
    if ptr_is_null(load_ptr(slots, 16)) == 0:
        return
    # Transfer TLS's owner into the registered slot before any header access.
    py_tls_exc_swap_slot(ptr_add(slots, 16))
    if ptr_is_null(load_ptr(slots, 16)) == 0:
        _func_call_adopt_owned(slots, tokens, 16)


def _func_call_restore_error(slots, tokens) -> None:
    if ptr_is_null(load_ptr(slots, 16)):
        return
    py_clear_exception()
    # Release through the token-bearing slot BEFORE transferring it to TLS.
    if pcc_gc_foreign_lease_release(ptr_add(slots, 16), load_i64(tokens, 16)) != 0:
        pcc_platform_abort()
        return
    store_i64(tokens, 16, 0)
    py_tls_exc_swap_slot(ptr_add(slots, 16))


@c_abi_export("py_func_call_kwargs")
def py_func_call_kwargs(callable_obj, args_tuple, kwargs):
    # The existing C ABI borrows inputs for this call. Keep each input stable
    # across binder/entry polls, including nested transparent adapters.
    roles: int = 0
    if ptr_is_null(callable_obj) == 0 and is_tagged_int(callable_obj) == 0:
        if load_i32(callable_obj, 8) == PY_TYPE_FUNC:
            roles = load_i32(callable_obj, 12)
    context: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    previous_forward: int = load_i32(global_addr("pcc_native_callable_forward_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 1)
    forward: int = (context & 1) if (roles & PY_FLAG_FUNC_TRANSPARENT_CALL) != 0 else 1
    store_i32(global_addr("pcc_native_callable_forward_context"), 0, forward)
    drive: int = 1 if (context & 1) != 0 and (roles & (PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0 and (roles & PY_FLAG_FUNC_TRANSPARENT_CALL) == 0 else 0
    slots = stack_alloc(88)
    # Counted leases for extracted children and NEW results, by slot offset.
    tokens = stack_alloc(88)
    memset(slots, 0, 88)
    memset(tokens, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_native_callable_result_frame_map"), slots)
    pcc_gc_store_root(ptr_add(slots, 64), callable_obj)
    pcc_gc_store_root(ptr_add(slots, 72), args_tuple)
    pcc_gc_store_root(ptr_add(slots, 80), kwargs)
    # slot0 = compiler-created child; slot1 = returned user value; slot2 =
    # pending exception protected across all owner cleanup. Slots3..7 own
    # captures, signature, inner captures, synthesized args and bound args.
    output_offset: int = 0 if drive else 8
    _func_call_kwargs_body(slots, output_offset, context & 2, 0)
    if drive and ptr_is_null(load_ptr(slots, 0)) == 0:
        store_ptr(slots, 8, py_gen_run_may_park_sync(load_ptr(slots, 0)))
        _func_call_adopt_owned(slots, tokens, 8)
    if ptr_is_null(load_ptr(slots, 8)):
        _func_call_keep_error(slots, tokens)
    _func_call_drop(slots, tokens, 0)
    _func_call_drop(slots, tokens, 56)
    _func_call_drop(slots, tokens, 48)
    _func_call_drop(slots, tokens, 40)
    _func_call_drop(slots, tokens, 32)
    _func_call_drop(slots, tokens, 24)
    _func_call_drop(slots, tokens, 80)
    _func_call_drop(slots, tokens, 72)
    _func_call_drop(slots, tokens, 64)
    _func_call_restore_error(slots, tokens)
    pcc_gc_frame_leave(slots)
    store_i32(global_addr("pcc_native_callable_forward_context"), 0, previous_forward)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, context)
    # This is the strictly terminal raw-ABI bridge. The counted output owner
    # stayed live through every callback; its last lease release precedes
    # the nonparking transfer to the caller.
    if pcc_gc_foreign_lease_release(ptr_add(slots, 8), load_i64(tokens, 8)) != 0:
        pcc_platform_abort()
        return null()
    store_i64(tokens, 8, 0)
    return pcc_gc_take_slot(ptr_add(slots, 8))


@c_abi_export("py_func_call_kwargs_snapshot")
def py_func_call_kwargs_snapshot(callable_obj, args_tuple, kwargs, captures_snapshot):
    # A compiler-owned capture-free snapshot is selected before evaluating
    # arguments. Bind its full signature, retaining the exact original tuple.
    if _prepared_method_captures_valid(captures_snapshot) == 0:
        return _func_type_error(cstr("invalid prepared method snapshot"))
    roles: int = 0
    if ptr_is_null(callable_obj) == 0 and is_tagged_int(callable_obj) == 0:
        if load_i32(callable_obj, 8) == PY_TYPE_FUNC:
            roles = load_i32(callable_obj, 12)
    context: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    previous_forward: int = load_i32(global_addr("pcc_native_callable_forward_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 1)
    forward: int = (context & 1) if (roles & PY_FLAG_FUNC_TRANSPARENT_CALL) != 0 else 1
    store_i32(global_addr("pcc_native_callable_forward_context"), 0, forward)
    drive: int = 1 if (context & 1) != 0 and (roles & (PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0 and (roles & PY_FLAG_FUNC_TRANSPARENT_CALL) == 0 else 0
    slots = stack_alloc(88)
    # Counted leases for extracted children and NEW results, by slot offset.
    tokens = stack_alloc(88)
    memset(slots, 0, 88)
    memset(tokens, 0, 88)
    pcc_gc_frame_enter(global_addr("pcc_native_callable_result_frame_map"), slots)
    pcc_gc_store_root(ptr_add(slots, 24), captures_snapshot)
    pcc_gc_store_root(ptr_add(slots, 64), callable_obj)
    pcc_gc_store_root(ptr_add(slots, 72), args_tuple)
    pcc_gc_store_root(ptr_add(slots, 80), kwargs)
    # slot0 = compiler-created child; slot1 = returned user value; slot2 =
    # pending exception protected across all owner cleanup. Slots3..7 own
    # captures, signature, inner captures, synthesized args and bound args.
    output_offset: int = 0 if drive else 8
    _func_call_kwargs_body(slots, output_offset, context & 2, 1)
    if drive and ptr_is_null(load_ptr(slots, 0)) == 0:
        store_ptr(slots, 8, py_gen_run_may_park_sync(load_ptr(slots, 0)))
        _func_call_adopt_owned(slots, tokens, 8)
    if ptr_is_null(load_ptr(slots, 8)):
        _func_call_keep_error(slots, tokens)
    _func_call_drop(slots, tokens, 0)
    _func_call_drop(slots, tokens, 56)
    _func_call_drop(slots, tokens, 48)
    _func_call_drop(slots, tokens, 40)
    _func_call_drop(slots, tokens, 32)
    _func_call_drop(slots, tokens, 24)
    _func_call_drop(slots, tokens, 80)
    _func_call_drop(slots, tokens, 72)
    _func_call_drop(slots, tokens, 64)
    _func_call_restore_error(slots, tokens)
    pcc_gc_frame_leave(slots)
    store_i32(global_addr("pcc_native_callable_forward_context"), 0, previous_forward)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, context)
    # This is the strictly terminal raw-ABI bridge. The counted output owner
    # stayed live through every callback; its last lease release precedes
    # the nonparking transfer to the caller.
    if pcc_gc_foreign_lease_release(ptr_add(slots, 8), load_i64(tokens, 8)) != 0:
        pcc_platform_abort()
        return null()
    store_i64(tokens, 8, 0)
    return pcc_gc_take_slot(ptr_add(slots, 8))


@c_abi_export("py_obj_call_sync")
def py_obj_call_sync(callable_obj, args, kwargs):
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 1)
    result = py_obj_call(callable_obj, args, kwargs)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return result


@c_abi_export("py_obj_call_default_sync")
def py_obj_call_default_sync(callable_obj, args, kwargs):
    # Preserve the slot dispatcher's default-only decision across the
    # synchronous-construction boundary; do not repeat metaclass lookup.
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 1)
    result = py_obj_call_default(callable_obj, args, kwargs)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return result


@c_abi_export("py_obj_call_context_is_deferred")
def py_obj_call_context_is_deferred() -> int:
    # The actual non-PyFunc semantic callee consumes this request too. Keep
    # TLS storage in its defining object; other objects use this owned query.
    return 1 if (load_i32(global_addr("pcc_native_callable_sync_context"), 0) & 1) == 0 else 0


@c_abi_export("py_obj_call_slots_sync")
def py_obj_call_slots_sync(callable_slot, args_slot, kwargs_slot, result_slot) -> int:
    # Construction consumes defer before special-method selection too.
    # Preserve the slot contract and restore context on both scalar outcomes.
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 1)
    status: int = py_obj_call_slots(callable_slot, args_slot, kwargs_slot, result_slot)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return status


@c_abi_export("py_obj_call_deferred")
def py_obj_call_deferred(callable_obj, args, kwargs):
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 0)
    result = py_obj_call(callable_obj, args, kwargs)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return result


@c_abi_export("py_obj_call_method_deferred")
def py_obj_call_method_deferred(method, receiver, args):
    # The compiler already performed descriptor lookup, before arguments.
    # Keep defer TLS in its defining owner and reuse ordinary loaded-method
    # invocation, including the callable-field/descriptor fallback (NULL self).
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, 0)
    result = py_obj_call_method(method, receiver, args)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return result


@c_abi_export("py_obj_call_forward")
def py_obj_call_forward(callable_obj, args, kwargs):
    # pcc.virtual_thread.forward_call(target, args, kwargs) lowers here.
    if _is_tuple(args) == 0:
        return _func_type_error(cstr("forward_call() arguments must be a tuple"))
    if ptr_is_null(kwargs) == 0 and _is_dict(kwargs) == 0:
        return _func_type_error(cstr("forward_call() keyword arguments must be a dict"))
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    forwarded: int = load_i32(global_addr("pcc_native_callable_forward_context"), 0)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, forwarded)
    result = py_obj_call(callable_obj, args, kwargs)
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return result


@c_abi_export("py_func_call_bound_forward")
def py_func_call_bound_forward(callable_obj, args):
    previous: int = load_i32(global_addr("pcc_native_callable_sync_context"), 0)
    forwarded: int = load_i32(global_addr("pcc_native_callable_forward_context"), 0) & 1
    # bit1 is a one-callee binder token, never forwarded to ordinary body calls.
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, forwarded | 2)
    result = py_func_call_kwargs(callable_obj, args, null())
    store_i32(global_addr("pcc_native_callable_sync_context"), 0, previous)
    return result


def _func_call_kwargs_body(slots, output_offset: int, already_bound: int, use_snapshot: int) -> None:
    callable_obj = load_ptr(slots, 64)
    args_tuple = load_ptr(slots, 72)
    kwargs = load_ptr(slots, 80)
    if py_call_validate_kwargs(kwargs) != 0:
        return
    fn = _checked_func(callable_obj)
    if ptr_is_null(fn):
        if ptr_is_null(callable_obj):
            _func_type_error(
                cstr("native function call received NULL callable")
            )
            return
        _func_type_error(
            cstr("native function call requires a function object")
        )
        return
    entry = load_ptr(fn, 56)
    if ptr_is_null(entry):
        _func_runtime_error_if_unset(
            cstr("py_func_call_kwargs"),
            cstr("native function object has no entry point")
        )
        return
    args = args_tuple
    made_args: int = 0
    if _is_none_or_null(args) != 0:
        args = py_tuple_new(0)
        store_ptr(slots, 48, args)
        made_args = 1
        if ptr_is_null(args):
            _func_runtime_error_if_unset(
                cstr("py_tuple_new"),
                cstr("native function could not create its argument tuple")
            )
            return
    if use_snapshot != 0:
        captures = load_ptr(slots, 24)
    else:
        captures = pcc_gc_load_ptr(fn, ptr_add(fn, 64))
        # This field load borrows from the function; the owned slot protects
        # it independently of function mutation.
        py_incref(captures)
        store_ptr(slots, 24, captures)
    actual_captures = captures
    sig = null()
    owns_actual_captures: int = 0

    captures_len: int = 0
    if _is_tuple(captures) != 0:
        captures_len = py_tuple_len(captures)
    if captures_len == 2:
        candidate = py_tuple_get(captures, 1)
        store_ptr(slots, 32, candidate)
        if _signature_valid(candidate) != 0:
            inner = py_tuple_get(captures, 0)
            store_ptr(slots, 40, inner)
            if ptr_is_null(inner):
                _func_clear_call_root(slots, 32)
                if made_args != 0:
                    _func_clear_call_root(slots, 48)
                _func_runtime_error_if_unset(
                    cstr("py_func_signature_from_captures"),
                    cstr("native function signature has no captures tuple")
                )
                return
            sig = candidate
            actual_captures = inner
            owns_actual_captures = 1
        else:
            if ptr_is_null(candidate) == 0:
                _func_clear_call_root(slots, 32)

    kwargs_are_empty: int = _kwargs_empty(kwargs)
    if ptr_is_null(sig) and kwargs_are_empty == 0:
        # A bound dict.update takes keywords (d.update(other, **kwargs)).
        updated = py_bound_dict_update_keywords(fn, args, kwargs)
        if ptr_is_null(updated) == 0 or py_err_occurred() != 0:
            store_ptr(slots, output_offset, updated)
            if ptr_is_null(updated) != 0:
                _func_keep_call_error(slots, 16)
            if made_args != 0:
                _func_clear_call_root(slots, 48)
            return
        # A positional-only native type member (str.find) rejects keywords
        # with CPython's method-descriptor message, directly or through the
        # bound method wrapper.
        if made_args != 0:
            _func_clear_call_root(slots, 48)
        if _member_keywords_rejected(fn, py_tuple_len(args)) == 0:
            _func_type_error(cstr("native function does not accept keywords"))
        return

    call_args = args
    owns_call_args: int = 0
    if ptr_is_null(sig) == 0 and already_bound == 0:
        if kwargs_are_empty != 0:
            call_args = _bind_signature_no_kwargs(sig, args, fn)
        else:
            call_args = _bind_signature(sig, args, kwargs, fn)
        store_ptr(slots, 56, call_args)
        if ptr_is_null(call_args):
            # Validate the binder's return before cleanup can run deallocators
            # and accidentally provide an unrelated pending exception.
            _func_runtime_error_if_unset(
                cstr("py_func_bind_signature"),
                cstr(
                    "native function argument binding returned NULL without exception"
                )
            )
            _func_clear_call_root(slots, 32)
            if owns_actual_captures != 0:
                _func_clear_call_root(slots, 40)
            if made_args != 0:
                _func_clear_call_root(slots, 48)
            return
        owns_call_args = 1

    # Caller and binder roots are authoritative after arbitrary callbacks;
    # reload every pointer we reuse.
    actual_captures = load_ptr(slots, 40) if owns_actual_captures else load_ptr(slots, 24)
    if owns_call_args:
        call_args = load_ptr(slots, 56)
    elif made_args:
        call_args = load_ptr(slots, 48)
    else:
        call_args = load_ptr(slots, 72)
    result = call_ptr2(entry, actual_captures, call_args)
    store_ptr(slots, output_offset, result)
    # The compiled entry owns its exception contract.  Check it before
    # releasing call temporaries so cleanup cannot mask a silent NULL return.
    if ptr_is_null(result):
        entry_name = load_ptr(load_ptr(slots, 64), 72)
        if ptr_is_null(entry_name):
            entry_name = cstr("<compiled native function>")
        _func_runtime_error_if_unset(
            entry_name,
            cstr("compiled native function returned NULL without exception")
        )
        _func_keep_call_error(slots, 16)
    if owns_call_args != 0:
        _func_clear_call_root(slots, 56)
    if ptr_is_null(sig) == 0:
        _func_clear_call_root(slots, 32)
    if owns_actual_captures != 0:
        _func_clear_call_root(slots, 40)
    if made_args != 0:
        _func_clear_call_root(slots, 48)
    return


@c_abi_export("py_func_call")
def py_func_call(callable_obj, args_tuple):
    return py_func_call_kwargs(callable_obj, args_tuple, null())


def _update_wrapper_copy_attr(wrapper, wrapped, name) -> int:
    value = py_obj_getattr(wrapped, name)
    if ptr_is_null(value):
        py_clear_exception()
        return 0
    status: int = py_obj_setattr(wrapper, name, value)
    py_decref(value)
    return status


@c_abi_export("py_functools_update_wrapper")
def py_functools_update_wrapper(wrapper, wrapped):
    if ptr_is_null(wrapper) or ptr_is_null(wrapped):
        return null()
    if _update_wrapper_copy_attr(wrapper, wrapped, cstr("__module__")) != 0:
        return null()
    if _update_wrapper_copy_attr(wrapper, wrapped, cstr("__name__")) != 0:
        return null()
    if _update_wrapper_copy_attr(wrapper, wrapped, cstr("__qualname__")) != 0:
        return null()
    if _update_wrapper_copy_attr(wrapper, wrapped, cstr("__doc__")) != 0:
        return null()
    # CPython 3.14's WRAPPER_ASSIGNMENTS: the lazy __annotate__, so wrapping
    # never evaluates the wrapped function's annotations.
    if _update_wrapper_copy_attr(wrapper, wrapped, cstr("__annotate__")) != 0:
        return null()
    if _update_wrapper_copy_attr(wrapper, wrapped, cstr("__type_params__")) != 0:
        return null()

    wrapper_dict = py_obj_getattr(wrapper, cstr("__dict__"))
    if ptr_is_null(wrapper_dict):
        py_clear_exception()
    wrapped_dict = py_obj_getattr(wrapped, cstr("__dict__"))
    if ptr_is_null(wrapped_dict):
        py_clear_exception()
    if ptr_is_null(wrapper_dict) == 0 and ptr_is_null(wrapped_dict) == 0:
        py_dict_update(wrapper_dict, wrapped_dict)
    py_decref(wrapper_dict)
    py_decref(wrapped_dict)

    if py_obj_setattr(wrapper, cstr("__wrapped__"), wrapped) != 0:
        return null()
    py_incref(wrapper)
    return wrapper


@c_abi_export("py_dealloc_func")
def py_dealloc_func(o) -> None:
    capi_self = pcc_gc_load_ptr(o, ptr_add(o, 24))
    capi_module = pcc_gc_load_ptr(o, ptr_add(o, 32))
    captures = pcc_gc_load_ptr(o, ptr_add(o, 64))
    self_obj = pcc_gc_load_ptr(o, ptr_add(o, 80))
    attrs = pcc_gc_load_ptr(o, ptr_add(o, 88))
    if ptr_is_null(capi_self) == 0:
        py_decref(capi_self)
    if ptr_is_null(capi_module) == 0:
        py_decref(capi_module)
    py_decref(captures)
    if ptr_is_null(self_obj) == 0:
        py_decref(self_obj)
    if ptr_is_null(attrs) == 0:
        py_decref(attrs)
    pcc_gc_free_object_memory(o)
