"""pcc-Python port of weakref.ref runtime support.

A weakref object is 64 bytes: header, target @16 (a weak edge), callback @24
(a strong edge), prev @32 / next @40 links, the referent's cached hash @48
(-1 until first hashed, as CPython's ``wr_hash``) and owner @56. The owner
(a borrowed edge, or null) is the instance of a ReferenceType subclass or the
proxy that keeps this object in its payload slot and stands for it: callbacks
and getweakrefs() see the owner. Nothing but the owner holds such a weakref.

Live weakrefs sit on one of two lists. ``py_weakref_head`` holds them
ordinarily. A collection's weak window (its early pass to its late clear)
holds ``py_weakref_late_head``: the refs without callbacks whose target the
early pass found unreachable, and every ref created inside the window. As in
CPython 3.15 (Python/gc.c handle_weakrefs, then the post-finalizer clear),
a ref with a callback is cleared before finalizers and a ref without one
keeps its target through them. The late clear visits only the late list, so
the window adds no pass over every weakref.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_IMMORTAL,
    PY_FLAG_WEAK_REFERENCED,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_COMPLEX,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_DICT,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_EXC,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_ITER,
    PY_TYPE_LIST,
    PY_TYPE_NONE,
    PY_TYPE_NOTIMPLEMENTED,
    PY_TYPE_PROPERTY,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_VALUEBOX,
    PY_TYPE_WEAKREF,
)

from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i32,
    define_global_i64,
    define_global_ptr_null,
    cstr,
    define_global_i32,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
)


py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_gc_backend0_is_weak_candidate = extern(
    "pcc_gc_backend0_is_weak_candidate", (c_ptr,), c_int64
)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
pcc_class_instance_builtin_payload_slot = extern(
    "pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
py_class_takes_weakrefs = extern("py_class_takes_weakrefs", (c_ptr,), c_int64)
py_func_type_tag = extern("py_func_type_tag", (c_ptr,), c_int64)
py_weakref_is_proxy = extern("py_weakref_is_proxy", (c_ptr,), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_note_frame_enter_local_checked = extern(
    "pcc_gc_note_frame_enter_local_checked", (c_ptr, c_ptr), c_int64
)
pcc_gc_note_frame_leave_local = extern(
    "pcc_gc_note_frame_leave_local", (c_ptr,), c_void
)
pcc_thread_no_park_enter = extern("pcc_thread_no_park_enter", (), c_void)
pcc_thread_no_park_exit = extern("pcc_thread_no_park_exit", (), c_void)
py_err_report_unraisable = extern("py_err_report_unraisable", (c_ptr, c_ptr), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_eq_value = extern("py_obj_eq_value", (c_ptr, c_ptr), c_int64)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
pcc_diagnostics_runtime_log_event_code = extern("pcc_diagnostics_runtime_log_event_code", (c_int32, c_int32, c_int64, c_int64, c_ptr), c_void)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)

_PENDING_WEAK_NEXT: int = 0
_PENDING_WEAK_ROOT: int = 8
_PENDING_WEAK_REF: int = 16
_PENDING_WEAK_CALLBACK: int = 24
_PENDING_WEAK_BYTES: int = 32
_PENDING_WEAK_HEAD: int = 0
_PENDING_WEAK_TAIL: int = 8
_TRACING_WEAK_SWEEP_CANDIDATE: int = 1024

_WEAK_CALLBACK_EXCEPTION_ROOT: int = 0
_WEAK_CALLBACK_EXCEPTION_BYTES: int = 8
define_global_i32("pcc_weakref_callback_exception_map", 1)

# Weakref object layout (bytes).
_WEAKREF_TARGET = 16
_WEAKREF_CALLBACK = 24
_WEAKREF_PREV = 32
_WEAKREF_NEXT = 40
_WEAKREF_HASH = 48
_WEAKREF_OWNER = 56
_WEAKREF_BYTES = 64
# Open weak windows: early passes not yet matched by their late clear. A
# finalizer's nested collection opens its own window inside its caller's.
define_global_i32("pcc_weakref_late_windows", 0)


# A sweep-local weakref index borrows linked records only while all mutators
# are stopped. A mutation invalidates it for the rest of the entire sweep;
# no raw record can then be consumed, including on an address reuse.
define_global_i32("pcc_weakref_layer_snapshot_active", 0)
define_global_i32("pcc_weakref_layer_snapshot_dirty", 0)
define_global_i64("pcc_gc_metric_layer_weak_registry_scans", 0)


def _invalidate_layer_snapshot() -> None:
    if atomic_load_i32(global_addr("pcc_weakref_layer_snapshot_active"), 0, "acquire") != 0:
        atomic_store_i32(global_addr("pcc_weakref_layer_snapshot_dirty"), 0, 1, "release")


# The target directory indexes every ref on the ordinary list by its target,
# so a dying target visits only its own refs (#16), as CPython visits only
# its weaklist. It is non-owning raw storage beside the main/late lists,
# which stay complete for cyclic collection and fail-closed use. Writers hold
# the recursive, no-park graph lock. An allocation failure retires it for the
# process; invalidation then walks the lists. Late-list refs are not indexed:
# that list is non-empty only inside a collection's weak window. No managed
# object or C-visible weakref layout changes.
_DIR_REF: int = 0
_DIR_TARGET: int = 8
_DIR_PREV: int = 16
_DIR_NEXT: int = 24
_DIR_ENTRY_BYTES: int = 32
_DIR_INDEX_STRIDE: int = 16
_DIR_INDEX_VALUE: int = 8
_DIR_INITIAL_SLOTS: int = 64
define_global_ptr_null("pcc_weak_target_slots")
define_global_ptr_null("pcc_weak_reverse_slots")
define_global_i64("pcc_weak_target_cap", 0)
define_global_i64("pcc_weak_target_count", 0)
define_global_i64("pcc_weak_target_used", 0)
define_global_i64("pcc_weak_reverse_cap", 0)
define_global_i64("pcc_weak_reverse_count", 0)
define_global_i64("pcc_weak_reverse_used", 0)
define_global_i32("pcc_weak_target_dir_disabled", 0)
pcc_gc_index_py_find = extern(
    "pcc_gc_index_py_find", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr
)
pcc_gc_index_py_find_slot = extern(
    "pcc_gc_index_py_find_slot", (c_ptr, c_int64, c_ptr), c_int64
)
pcc_gc_index_py_insert = extern(
    "pcc_gc_index_py_insert",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64
)
pcc_gc_index_py_remove = extern(
    "pcc_gc_index_py_remove", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_int64), c_ptr
)


# What a weakref is to its target. CPython shares one basic ref (exactly
# ReferenceType, no callback) and one basic proxy among all who ask.
_BASIC_REF: int = 1
_BASIC_PROXY: int = 2
_OTHER_REF: int = 3


def _weakref_kind(wr) -> int:
    if ptr_is_null(load_ptr(wr, _WEAKREF_CALLBACK)) == 0:
        return _OTHER_REF
    owner = load_ptr(wr, _WEAKREF_OWNER)
    if ptr_is_null(owner) != 0:
        return _BASIC_REF
    return _BASIC_PROXY if py_weakref_is_proxy(owner) != 0 else _OTHER_REF


def _target_directory_supported() -> int:
    # The one collector never moves an object: a target's address names it
    # for its whole life, so the directory is always maintained.
    return 1


def _target_directory_available() -> int:
    return 1 if (_target_directory_supported() != 0
                 and load_i32(global_addr("pcc_weak_target_dir_disabled"), 0) == 0) else 0


def _target_directory_disable_locked() -> None:
    # The reverse index owns every entry. Retire once, without following
    # either managed pointer, then use the unchanged linked-list path.
    if load_i32(global_addr("pcc_weak_target_dir_disabled"), 0) != 0:
        return
    store_i32(global_addr("pcc_weak_target_dir_disabled"), 0, 1)
    slots = global_load_ptr("pcc_weak_reverse_slots")
    capacity: int = load_i64(global_addr("pcc_weak_reverse_cap"), 0)
    i: int = 0
    while i < capacity:
        offset: int = i * _DIR_INDEX_STRIDE
        if ptr_is_null(load_ptr(slots, offset)) == 0:
            free(load_ptr(slots, offset + _DIR_INDEX_VALUE))
        i += 1
    free(slots)
    free(global_load_ptr("pcc_weak_target_slots"))
    global_store_ptr("pcc_weak_reverse_slots", null())
    global_store_ptr("pcc_weak_target_slots", null())


def _target_directory_head(target):
    return pcc_gc_index_py_find(global_addr("pcc_weak_target_slots"),
                                global_addr("pcc_weak_target_cap"), target, 1)


def _target_directory_set_head_locked(target, entry) -> int:
    slots = global_load_ptr("pcc_weak_target_slots")
    if ptr_is_null(slots) == 0:
        slot: int = pcc_gc_index_py_find_slot(
            slots, load_i64(global_addr("pcc_weak_target_cap"), 0), target,
        )
        if slot >= 0:
            store_ptr(slots, slot * _DIR_INDEX_STRIDE + _DIR_INDEX_VALUE, entry)
            return 1
    return pcc_gc_index_py_insert(
        global_addr("pcc_weak_target_slots"), global_addr("pcc_weak_target_cap"),
        global_addr("pcc_weak_target_count"), global_addr("pcc_weak_target_used"),
        target, entry, 1, 1, _DIR_INITIAL_SLOTS,
    )


def _target_directory_link_locked(ref) -> None:
    if _target_directory_available() == 0:
        return
    target = load_ptr(ref, _WEAKREF_TARGET)
    if ptr_is_null(target) != 0:
        return
    old = _target_directory_head(target)
    entry = malloc(_DIR_ENTRY_BYTES)
    if ptr_is_null(entry) != 0:
        _target_directory_disable_locked()
        return
    store_ptr(entry, _DIR_REF, ref)
    store_ptr(entry, _DIR_TARGET, target)
    store_ptr(entry, _DIR_PREV, null())
    store_ptr(entry, _DIR_NEXT, old)
    if pcc_gc_index_py_insert(
        global_addr("pcc_weak_reverse_slots"), global_addr("pcc_weak_reverse_cap"),
        global_addr("pcc_weak_reverse_count"), global_addr("pcc_weak_reverse_used"),
        ref, entry, 1, 1, _DIR_INITIAL_SLOTS,
    ) != 1:
        free(entry)
        _target_directory_disable_locked()
        return
    if _target_directory_set_head_locked(target, entry) != 1:
        _target_directory_disable_locked()
        return
    if ptr_is_null(old) == 0:
        store_ptr(old, _DIR_PREV, entry)
        if _weakref_kind(ref) != _BASIC_REF:
            _target_directory_step_back_locked(target, entry)


def _target_directory_step_back_locked(target, entry) -> None:
    """Move a new head record behind the target's basic ref and basic proxy,
    CPython's list order: a lookup of either stops at the second record."""
    kind: int = _weakref_kind(load_ptr(entry, _DIR_REF))
    place = null()
    nxt = load_ptr(entry, _DIR_NEXT)
    while ptr_is_null(nxt) == 0:
        next_kind: int = _weakref_kind(load_ptr(nxt, _DIR_REF))
        if next_kind == _OTHER_REF or next_kind >= kind:
            break
        place = nxt
        nxt = load_ptr(nxt, _DIR_NEXT)
    if ptr_is_null(place) != 0:
        return
    first = load_ptr(entry, _DIR_NEXT)
    store_ptr(first, _DIR_PREV, null())
    store_ptr(place, _DIR_NEXT, entry)
    store_ptr(entry, _DIR_PREV, place)
    store_ptr(entry, _DIR_NEXT, nxt)
    if ptr_is_null(nxt) == 0:
        store_ptr(nxt, _DIR_PREV, entry)
    _target_directory_set_head_locked(target, first)


def _target_directory_unlink_locked(ref) -> None:
    if _target_directory_available() == 0:
        return
    entry = pcc_gc_index_py_remove(
        global_addr("pcc_weak_reverse_slots"), global_addr("pcc_weak_reverse_cap"),
        global_addr("pcc_weak_reverse_count"), global_addr("pcc_weak_reverse_used"),
        ref, 1,
    )
    if ptr_is_null(entry) != 0:
        return
    target = load_ptr(entry, _DIR_TARGET)
    prev = load_ptr(entry, _DIR_PREV)
    nxt = load_ptr(entry, _DIR_NEXT)
    if ptr_is_null(prev) == 0:
        store_ptr(prev, _DIR_NEXT, nxt)
    elif ptr_is_null(nxt) == 0:
        _target_directory_set_head_locked(target, nxt)
    else:
        pcc_gc_index_py_remove(
            global_addr("pcc_weak_target_slots"), global_addr("pcc_weak_target_cap"),
            global_addr("pcc_weak_target_count"), global_addr("pcc_weak_target_used"),
            target, 1,
        )
    if ptr_is_null(nxt) == 0:
        store_ptr(nxt, _DIR_PREV, prev)
    free(entry)


def _target_directory_drop_locked(target) -> None:
    """Retire every directory record of a dying target; its refs stay linked.

    Each ref has at most one record, found by its reverse entry. A reverse
    entry naming another record breaks that invariant: retire the whole
    directory instead of trusting it.
    """
    entry = _target_directory_head(target)
    if ptr_is_null(entry) != 0:
        return
    while ptr_is_null(entry) == 0:
        nxt = load_ptr(entry, _DIR_NEXT)
        removed = pcc_gc_index_py_remove(
            global_addr("pcc_weak_reverse_slots"), global_addr("pcc_weak_reverse_cap"),
            global_addr("pcc_weak_reverse_count"), global_addr("pcc_weak_reverse_used"),
            load_ptr(entry, _DIR_REF), 1,
        )
        if ptr_eq(removed, entry) == 0:
            _target_directory_disable_locked()
            return
        free(entry)
        entry = nxt
    pcc_gc_index_py_remove(
        global_addr("pcc_weak_target_slots"), global_addr("pcc_weak_target_cap"),
        global_addr("pcc_weak_target_count"), global_addr("pcc_weak_target_used"),
        target, 1,
    )


def _retarget_weak(ref, resolved) -> None:
    # Moving configurations use the legacy path. An unexpected remap in an
    # indexed configuration must not leave a trusted incomplete directory.
    if _target_directory_supported() != 0:
        pcc_py_gc_minor_graph_lock()
        _target_directory_disable_locked()
        _invalidate_layer_snapshot()
        store_ptr(ref, _WEAKREF_TARGET, resolved)
        pcc_py_gc_minor_graph_unlock()
    else:
        _invalidate_layer_snapshot()
        store_ptr(ref, _WEAKREF_TARGET, resolved)


def _py_none():
    return global_load_ptr("py_None")


def _unlink(wr) -> None:
    if _target_directory_supported() != 0:
        pcc_py_gc_minor_graph_lock()
        _target_directory_unlink_locked(wr)
        _unlink_raw(wr)
        pcc_py_gc_minor_graph_unlock()
    else:
        _unlink_raw(wr)


def _unlink_raw(wr) -> None:
    _invalidate_layer_snapshot()
    prev = load_ptr(wr, 32)
    nxt = load_ptr(wr, 40)
    if ptr_eq(prev, wr) != 0:
        store_ptr(wr, 32, null())
        store_ptr(wr, 40, null())
        return
    if ptr_is_null(prev) != 0:
        if ptr_eq(global_load_ptr("py_weakref_head"), wr) != 0:
            global_store_ptr("py_weakref_head", nxt)
        elif ptr_eq(global_load_ptr("py_weakref_late_head"), wr) != 0:
            global_store_ptr("py_weakref_late_head", nxt)
        else:
            store_ptr(wr, 40, null())
            return
    else:
        if ptr_eq(load_ptr(prev, 40), wr) == 0:
            store_ptr(wr, 32, null())
            store_ptr(wr, 40, null())
            return
        store_ptr(prev, 40, nxt)
    if ptr_is_null(nxt) == 0:
        store_ptr(nxt, 32, prev)
    store_ptr(wr, 32, null())
    store_ptr(wr, 40, null())


def _link_main(wr) -> None:
    if _target_directory_supported() != 0:
        pcc_py_gc_minor_graph_lock()
        _target_directory_link_locked(wr)
        _link_main_raw(wr)
        pcc_py_gc_minor_graph_unlock()
    else:
        _link_main_raw(wr)


def _link_main_raw(wr) -> None:
    _invalidate_layer_snapshot()
    head = global_load_ptr("py_weakref_head")
    store_ptr(wr, _WEAKREF_PREV, null())
    store_ptr(wr, _WEAKREF_NEXT, head)
    if ptr_is_null(head) == 0:
        store_ptr(head, _WEAKREF_PREV, wr)
    global_store_ptr("py_weakref_head", wr)


def _link_late(wr) -> None:
    if _target_directory_supported() != 0:
        pcc_py_gc_minor_graph_lock()
        _link_late_raw(wr)
        pcc_py_gc_minor_graph_unlock()
    else:
        _link_late_raw(wr)


def _link_late_raw(wr) -> None:
    _invalidate_layer_snapshot()
    head = global_load_ptr("py_weakref_late_head")
    store_ptr(wr, _WEAKREF_PREV, null())
    store_ptr(wr, _WEAKREF_NEXT, head)
    if ptr_is_null(head) == 0:
        store_ptr(head, _WEAKREF_PREV, wr)
    global_store_ptr("py_weakref_late_head", wr)


def _message_append(message, length: int, text, count: int) -> int:
    index: int = 0
    while index < count:
        store_i8(message, length, load_i8(text, index))
        length = length + 1
        index = index + 1
    return length


def _weakref_refuse(target) -> None:
    """TypeError: cannot create weak reference to '<type>' object."""
    message = stack_alloc(160)
    prefix = cstr("cannot create weak reference to '")
    length: int = _message_append(message, 0, prefix, strlen(prefix))
    if is_tagged_int(target) != 0:
        name_int = cstr("int")
        length = _message_append(message, length, name_int, strlen(name_int))
    else:
        name = py_obj_type_name(target)
        if ptr_is_null(name) == 0:
            count: int = py_str_byte_len(name)
            if count > 100:
                count = 100
            length = _message_append(message, length, py_str_utf8(name), count)
            py_decref(name)
    suffix = cstr("' object")
    length = _message_append(message, length, suffix, strlen(suffix))
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))


def _weakref_target_refused(target) -> int:
    """1 with CPython's TypeError when ``target`` has no weak-reference list."""
    if is_tagged_int(target) != 0:
        _weakref_refuse(target)
        return 1
    tag: int = load_i32(target, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_VALUEBOX:
        # A box's lifetime is unpredictable: every boxing makes a new one.
        # The compile-time diagnostic catches the static form.
        py_raise_owned(py_exc_new(3, cstr("cannot create weak reference to a valueclass payload")))
        return 1
    if (tag == PY_TYPE_INSTANCE or tag == PY_TYPE_EXC
            or (tag >= PY_TYPE_USER_CLASS_START and pcc_capi_is_cext_type_tag(tag) == 0)):
        # Both keep their class at the same offset.
        if py_class_takes_weakrefs(pcc_gc_load_ptr(target, ptr_add(target, PYINSTANCEOBJECT_CLS_OFFSET))) != 0:
            return 0
    elif tag == PY_TYPE_FUNC:
        # Functions and bound methods have the list. A slot wrapper, a
        # method-wrapper and a method descriptor have none.
        kind: int = py_func_type_tag(target)
        if kind != -7 and kind != -8 and kind != -9:
            return 0
    elif not (tag == PY_TYPE_NONE or tag == PY_TYPE_BOOL or tag == PY_TYPE_INT
              or tag == PY_TYPE_FLOAT or tag == PY_TYPE_STR or tag == PY_TYPE_LIST
              or tag == PY_TYPE_DICT or tag == PY_TYPE_TUPLE or tag == PY_TYPE_COMPLEX
              or tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_ELLIPSIS
              or tag == PY_TYPE_NOTIMPLEMENTED or tag == PY_TYPE_ITER or tag == PY_TYPE_WEAKREF
              or tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD or tag == PY_TYPE_PROPERTY):
        return 0
    if py_err_occurred() == 0:
        _weakref_refuse(target)
    return 1


def _retain_live(value) -> int:
    """Take a reference unless ``value`` is already dying: 1 when taken."""
    count: int = atomic_load_i64(value, 0, "relaxed")
    while count > 0:
        if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) != 0:
            return 0
        seen: int = atomic_cas_i64(value, 0, count, count + 1, "acquire", "relaxed")
        if seen == count:
            return 1
        count = seen
    return 0


def _stands_for(wr):
    """The object programs see for ``wr``: its owner, or itself."""
    owner = load_ptr(wr, _WEAKREF_OWNER)
    if ptr_is_null(owner) != 0:
        return wr
    return owner


def _basic_ref_find(target, proxy_class):
    """A NEW reference to the target's basic ref, or to its basic proxy of
    ``proxy_class``; NULL when it has none. The caller owns ``target``."""
    if (load_i32(target, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_WEAK_REFERENCED) == 0:
        return null()
    wanted: int = _BASIC_REF if ptr_is_null(proxy_class) != 0 else _BASIC_PROXY
    found = null()
    pcc_py_gc_minor_graph_lock()
    if _target_directory_available() != 0:
        # Basic records come first (_target_directory_step_back_locked).
        entry = _target_directory_head(target)
        while ptr_is_null(found) != 0 and ptr_is_null(entry) == 0:
            kind: int = _weakref_kind(load_ptr(entry, _DIR_REF))
            if kind == wanted:
                found = _basic_ref_take(load_ptr(entry, _DIR_REF), proxy_class)
            entry = load_ptr(entry, _DIR_NEXT)
            if kind == _OTHER_REF:
                entry = null()
    else:
        found = _basic_ref_walk(global_load_ptr("py_weakref_head"), target, wanted, proxy_class)
    if ptr_is_null(found) != 0:
        found = _basic_ref_walk(global_load_ptr("py_weakref_late_head"), target, wanted, proxy_class)
    pcc_py_gc_minor_graph_unlock()
    return found


def _basic_ref_walk(wr, target, wanted: int, proxy_class):
    while ptr_is_null(wr) == 0:
        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0 and _weakref_kind(wr) == wanted:
            found = _basic_ref_take(wr, proxy_class)
            if ptr_is_null(found) == 0:
                return found
        wr = load_ptr(wr, _WEAKREF_NEXT)
    return null()


def _basic_ref_take(wr, proxy_class):
    shown = _stands_for(wr)
    if ptr_is_null(proxy_class) == 0:
        if ptr_eq(load_ptr(shown, PYINSTANCEOBJECT_CLS_OFFSET), proxy_class) == 0:
            return null()
    if _retain_live(shown) == 0:
        return null()
    return shown


@c_abi_export("py_weakref_new")
def py_weakref_new(target, callback):
    """``weakref.ref(target[, callback])``: a NEW reference to the target's
    basic ref when there is no callback."""
    if ptr_is_null(target) != 0:
        return null()
    if ptr_eq(callback, _py_none()) != 0:
        callback = null()
    if ptr_is_null(callback) != 0 and is_tagged_int(target) == 0:
        shared = _basic_ref_find(target, null())
        if ptr_is_null(shared) == 0:
            return shared
    return _weakref_create(target, callback, null())


@c_abi_export("py_weakref_new_held")
def py_weakref_new_held(target, callback, cls, proxy: int):
    """A NEW instance of ``cls``, a ReferenceType subclass or a proxy class,
    that holds a weak reference to ``target`` in its payload slot."""
    if ptr_eq(callback, _py_none()) != 0:
        callback = null()
    if proxy != 0 and ptr_is_null(callback) != 0 and is_tagged_int(target) == 0:
        shared = _basic_ref_find(target, cls)
        if ptr_is_null(shared) == 0:
            return shared
    instance = py_instance_new(cls)
    if ptr_is_null(instance) != 0:
        return null()
    wr = _weakref_create(target, callback, instance)
    if ptr_is_null(wr) != 0:
        py_decref(instance)
        return null()
    pcc_gc_store_ptr(instance, pcc_class_instance_builtin_payload_slot(instance, cls), wr)
    py_decref(wr)
    return instance


def _weakref_create(target, callback, owner):
    if _weakref_target_refused(target) != 0:
        return null()
    wr = pcc_gc_alloc(_WEAKREF_BYTES, PY_TYPE_WEAKREF, 0)
    if ptr_is_null(wr) != 0:
        return null()
    store_i64(wr, 0, 1)
    store_i32(wr, 8, PY_TYPE_WEAKREF)        # PY_TYPE_WEAKREF
    store_ptr(wr, _WEAKREF_TARGET, target)
    store_ptr(wr, _WEAKREF_CALLBACK, null())
    store_ptr(wr, _WEAKREF_PREV, null())
    store_ptr(wr, _WEAKREF_NEXT, null())
    store_i64(wr, _WEAKREF_HASH, -1)
    store_ptr(wr, _WEAKREF_OWNER, owner)
    if ptr_is_null(callback) == 0:
        pcc_gc_store_ptr(wr, ptr_add(wr, _WEAKREF_CALLBACK), callback)

    # The weak target is not a strong edge, but the callback is. GC0
    # must see this owner to distinguish a live callback from a weakref
    # participating in the same unreachable cycle as its target.
    py_gc_track(wr)
    if (load_i32(wr, 12) & 2) == 0:
        # Tracking can allocate while GC0's table is materialized. The
        # object is still private: release its callback without ever
        # leaving an untracked node in the weak-reference chain.
        py_decref(wr)
        py_raise_owned(py_exc_new(19, cstr("weak reference tracking failed")))
        return null()
    # The deallocator skips invalidation for a target without this bit. The
    # creator still owns the target, so its last release orders this store
    # before that check. Other flag writers may run concurrently: or it in.
    atomic_rmw_i32("or", target, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_WEAK_REFERENCED,
                   "relaxed")
    if load_i32(global_addr("pcc_weakref_late_windows"), 0) != 0:
        # Created by a weak callback or finalizer: the open window's late
        # clear decides it with the refs that kept their targets.
        _link_late(wr)
    else:
        _link_main(wr)
    pcc_diagnostics_runtime_log_event_code(4, 1, load_i32(target, 8), 0 if ptr_is_null(callback) != 0 else 1, target)
    return wr


def _incref_unless_dying(target) -> int:
    """Take a reference; 0 when the last one is gone and none was taken."""
    if (load_i32(target, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return 1
    count: int = atomic_load_i64(target, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed")
    while count > 0:
        seen: int = atomic_cas_i64(
            target, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count + 1, "relaxed", "relaxed")
        if seen == count:
            return 1
        count = seen
    if count == 0:
        return 0
    # A collector's state, which only py_incref knows.
    py_incref(target)
    return 1


@c_abi_export("py_weakref_call")
def py_weakref_call(ref):
    if ptr_is_null(ref) != 0:
        return null()
    if is_tagged_int(ref) != 0:
        return null()
    if load_i32(ref, 8) != PY_TYPE_WEAKREF:
        return null()
    if load_i32(global_addr("pcc_gc_refcount_fast"), 0) == 0:
        # Another thread may drop the target's last reference meanwhile. Its
        # deallocator clears this reference under the graph lock before the
        # memory goes away, so the target can be read while the lock is held.
        pcc_py_gc_minor_graph_lock()
        target = load_ptr(ref, 16)
        if ptr_is_null(target) == 0 and _incref_unless_dying(target) == 0:
            target = null()
        pcc_py_gc_minor_graph_unlock()
        if ptr_is_null(target) != 0:
            target = _py_none()
            py_incref(target)
        return target
    target = load_ptr(ref, 16)
    if ptr_is_null(target) != 0:
        none_obj = _py_none()
        py_incref(none_obj)
        return none_obj
    resolved = target
    if ptr_eq(resolved, target) == 0:
        _retarget_weak(ref, resolved)
        target = resolved
    py_incref(target)
    return target


def _take_ref(wr, target, items, count: int) -> int:
    """Count ``wr`` if it is a live ref to ``target``, and retain what it
    stands for in ``items`` unless that is null: the new count."""
    if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) == 0:
        return count
    shown = _stands_for(wr)
    if ptr_is_null(items) != 0:
        return count + 1 if load_i64(shown, 0) > 0 else count
    if _retain_live(shown) == 0:
        return count
    # The late list and directory fallback are newest first. Only the two
    # shared basic records precede that order in getweakrefs(). A proxy or
    # subclass is shown as its owner, so never read its weakref fields.
    slot: int = count
    if count > 0 and ptr_is_null(load_ptr(wr, _WEAKREF_CALLBACK)) != 0:
        kind: int = _weakref_kind(wr)
        if kind != _OTHER_REF:
            slot = 0
            first = load_ptr(items, 0)
            if (kind == _BASIC_PROXY
                    and load_i32(first, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_WEAKREF
                    and _weakref_kind(first) == _BASIC_REF):
                slot = 1
            index: int = count
            while index > slot:
                store_ptr(items, index * 8, load_ptr(items, (index - 1) * 8))
                index -= 1
    store_ptr(items, slot * 8, shown)
    return count + 1


def _take_refs_locked(target, items) -> int:
    count: int = 0
    late = global_load_ptr("py_weakref_late_head")
    while ptr_is_null(late) == 0:
        count = _take_ref(late, target, items, count)
        late = load_ptr(late, _WEAKREF_NEXT)
    if _target_directory_available() != 0:
        entry = _target_directory_head(target)
        while ptr_is_null(entry) == 0:
            count = _take_ref(load_ptr(entry, _DIR_REF), target, items, count)
            entry = load_ptr(entry, _DIR_NEXT)
    else:
        wr = global_load_ptr("py_weakref_head")
        while ptr_is_null(wr) == 0:
            count = _take_ref(wr, target, items, count)
            wr = load_ptr(wr, _WEAKREF_NEXT)
    return count


@c_abi_export("py_weakref_refs_of")
def py_weakref_refs_of(target, out) -> int:
    """The number of weak references and proxies to ``target``, each appended
    to list ``out`` unless that is null, in CPython's order: the basic ref,
    the basic proxy, then the others, youngest first."""
    if (ptr_is_null(target) != 0 or is_tagged_int(target) != 0
            or (load_i32(target, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_WEAK_REFERENCED) == 0):
        return 0
    items = null()
    pcc_py_gc_minor_graph_lock()
    count: int = _take_refs_locked(target, null())
    if count > 0 and ptr_is_null(out) == 0:
        items = malloc(count * 8)
        count = 0
        if ptr_is_null(items) == 0:
            count = _take_refs_locked(target, items)
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(items) == 0:
        index: int = 0
        while index < count:
            shown = load_ptr(items, index * 8)
            py_list_append(out, shown)
            py_decref(shown)
            index += 1
        free(items)
    return count


@c_abi_export("py_weakref_count")
def py_weakref_count(target) -> int:
    return py_weakref_refs_of(target, null())


@c_abi_export("py_weakref_first")
def py_weakref_first(target):
    """What the ``__weakref__`` of an instance reads, NEW: its first weak
    reference or None; NULL when its class keeps none, with an exception only
    if finding that out raised."""
    cls = pcc_gc_load_ptr(target, ptr_add(target, PYINSTANCEOBJECT_CLS_OFFSET))
    if py_class_takes_weakrefs(cls) == 0:
        return null()
    refs = py_list_new(0)
    if ptr_is_null(refs) != 0:
        return null()
    if py_weakref_refs_of(target, refs) > 0:
        first = py_list_get(refs, 0)
    else:
        first = _py_none()
        py_incref(first)
    py_decref(refs)
    return first


@c_abi_export("py_weakref_callback")
def py_weakref_callback(wr):
    """``wr.__callback__``: a NEW reference to the callback, or None."""
    callback = null()
    pcc_py_gc_minor_graph_lock()
    callback = load_ptr(wr, _WEAKREF_CALLBACK)
    if ptr_is_null(callback) != 0:
        callback = _py_none()
    py_incref(callback)
    pcc_py_gc_minor_graph_unlock()
    return callback


@c_abi_export("py_weakref_hash")
def py_weakref_hash(ref) -> int:
    """CPython weakref_hash: the referent's hash, cached on first use."""
    cached: int = load_i64(ref, _WEAKREF_HASH)
    if cached != -1:
        return cached
    target = py_weakref_call(ref)
    if ptr_is_null(target) != 0:
        return -1
    if ptr_eq(target, _py_none()) != 0:
        py_decref(target)
        py_raise_owned(py_exc_new(3, cstr("weak object has gone away")))
        return -1
    hashed: int = py_obj_hash(target)
    py_decref(target)
    if py_err_occurred() != 0:
        # A recursive hash may have cached a success before this outer
        # invocation failed. CPython overwrites that cache with -1 on error.
        store_i64(ref, _WEAKREF_HASH, -1)
        return -1
    store_i64(ref, _WEAKREF_HASH, hashed)
    return hashed


@c_abi_export("py_weakref_eq")
def py_weakref_eq(a, b) -> int:
    """CPython weakref_richcompare for ==: live referents compare, else identity."""
    first = py_weakref_call(a)
    if ptr_is_null(first) != 0:
        return ptr_eq(a, b)
    second = py_weakref_call(b)
    if ptr_is_null(second) != 0:
        py_decref(first)
        return ptr_eq(a, b)
    none_obj = _py_none()
    result: int = 0
    if ptr_eq(first, none_obj) != 0 or ptr_eq(second, none_obj) != 0:
        result = ptr_eq(a, b)
    else:
        result = py_obj_eq_value(first, second)
    py_decref(first)
    py_decref(second)
    return result


def _weakref_run_callback(wr, detached) -> None:
    """Report callback errors, preserving the caller's pending exception.
    A terminal queue already owns the callback. A cycle collection leaves
    the callback on the weakref and needs a temporary reference here."""
    callback = detached
    if ptr_is_null(callback) != 0:
        callback = pcc_gc_load_ptr(wr, ptr_add(wr, _WEAKREF_CALLBACK))
        if ptr_is_null(callback) == 0:
            py_incref(callback)
    if ptr_is_null(callback) == 0:
        shown = _stands_for(wr)
        saved = stack_alloc(_WEAK_CALLBACK_EXCEPTION_BYTES)
        store_ptr(saved, _WEAK_CALLBACK_EXCEPTION_ROOT, null())
        registered: int = 0
        saved_owner: int = 0
        if ptr_is_null(py_current_exception()) == 0:
            # TLS remains the only owner until the empty activation-private
            # slot is known to be traced. Keep no borrowed address across the
            # registration guard's exit, which permits relocation.
            pcc_thread_no_park_enter()
            status: int = pcc_gc_note_frame_enter_local_checked(
                global_addr("pcc_weakref_callback_exception_map"), saved
            )
            pcc_thread_no_park_exit()
            if status != 1:
                pcc_platform_abort()
                return
            registered = 1
            py_tls_exc_swap_slot(saved)
            saved_owner = 1
        args = py_tuple_new(1)
        if ptr_is_null(args) == 0:
            pcc_diagnostics_runtime_log_event_code(4, 3, 0, 0, wr)
            py_tuple_set_item(args, 0, shown)
            # A weakref callback is an unraisable boundary: report its error.
            result = py_obj_call(callback, args, _py_none())
            if ptr_is_null(result) == 0:
                py_decref(result)
            else:
                py_err_report_unraisable(cstr("Exception ignored while calling weakref callback"), callback)
            py_decref(args)
        py_clear_exception()
        if saved_owner != 0:
            py_tls_exc_swap_slot(saved)
        if registered != 0:
            pcc_gc_note_frame_leave_local(saved)
        if ptr_is_null(detached) != 0:
            py_decref(callback)


def _drop_callback_queue(pending) -> None:
    """Release a prepared or completed queue, callback before its weakref."""
    while ptr_is_null(pending) == 0:
        entry = pending
        pending = load_ptr(entry, _PENDING_WEAK_NEXT)
        callback = load_ptr(entry, _PENDING_WEAK_CALLBACK)
        if ptr_is_null(callback) == 0:
            py_decref(callback)
        py_decref(load_ptr(entry, _PENDING_WEAK_ROOT))
        free(entry)


def _queue_callback_hold(wr, pending_cell) -> int:
    """Append a counted hold on what ``wr`` stands for to a callback queue.

    ``pending_cell`` holds the queue's head @0 and tail @8. Returns 0, or -1
    after aborting on allocation failure. Every earlier hold is
    released first: a pass that prepares its holds before clearing any target
    then leaves neither a partial invalidation nor a retained owner.
    """
    entry = malloc(_PENDING_WEAK_BYTES)
    if ptr_is_null(entry) != 0:
        _drop_callback_queue(load_ptr(pending_cell, 0))
        store_ptr(pending_cell, 0, null())
        store_ptr(pending_cell, 8, null())
        pcc_platform_abort()
        return -1
    store_ptr(entry, _PENDING_WEAK_NEXT, null())
    held = _stands_for(wr)
    store_ptr(entry, _PENDING_WEAK_ROOT, held)
    store_ptr(entry, _PENDING_WEAK_REF, wr)
    store_ptr(entry, _PENDING_WEAK_CALLBACK, null())
    py_incref(held)
    tail = load_ptr(pending_cell, 8)
    if ptr_is_null(tail) != 0:
        store_ptr(pending_cell, 0, entry)
    else:
        store_ptr(tail, _PENDING_WEAK_NEXT, entry)
    store_ptr(pending_cell, 8, entry)
    return 0


def _detach_terminal_callbacks(pending) -> None:
    """Transfer the strong edges only after all queue allocations succeeded.

    CPython's PyObject_ClearWeakRefs clears every callback attribute before
    running the first callback. The graph lock keeps these slots stable and
    the take neither changes the count nor runs user code.
    """
    while ptr_is_null(pending) == 0:
        wr = load_ptr(pending, _PENDING_WEAK_REF)
        callback = pcc_gc_take_slot(ptr_add(wr, _WEAKREF_CALLBACK))
        store_ptr(pending, _PENDING_WEAK_CALLBACK, callback)
        pending = load_ptr(pending, _PENDING_WEAK_NEXT)


def _run_callback_queue(pending) -> None:
    """Match the different lifetimes in immediate and cyclic disposal."""
    completed = null()
    while ptr_is_null(pending) == 0:
        entry = pending
        pending = load_ptr(entry, _PENDING_WEAK_NEXT)
        detached = load_ptr(entry, _PENDING_WEAK_CALLBACK)
        _weakref_run_callback(load_ptr(entry, _PENDING_WEAK_REF), detached)
        if ptr_is_null(detached) != 0:
            py_decref(load_ptr(entry, _PENDING_WEAK_ROOT))
            free(entry)
        else:
            # PyObject_ClearWeakRefs keeps all pairs until the last call
            # returns. Its tuple then drops them in reverse order, which
            # a callback object's __del__ can observe. Reuse the links.
            store_ptr(entry, _PENDING_WEAK_NEXT, completed)
            completed = entry
    _drop_callback_queue(completed)


def _callback_can_run(wr) -> int:
    """Whether ``wr`` has a callback and what it stands for is not dying."""
    if ptr_is_null(load_ptr(wr, _WEAKREF_CALLBACK)) != 0:
        return 0
    shown = _stands_for(wr)
    if (load_i32(shown, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) != 0:
        return 0
    return 1 if load_i64(shown, 0) > 0 else 0


def _open_late_window():
    """Return the tail after which the stopped collector can defer old refs."""
    windows: int = load_i32(global_addr("pcc_weakref_late_windows"), 0)
    store_i32(global_addr("pcc_weakref_late_windows"), 0, windows + 1)
    tail = null()
    wr = global_load_ptr("py_weakref_late_head")
    while ptr_is_null(wr) == 0:
        tail = wr
        wr = load_ptr(wr, _WEAKREF_NEXT)
    return tail


def _defer_weakref(wr, tail):
    """Append a callback-free ref in scan order and return the new tail.

    Distinct ReferenceType subclass instances may have no callbacks. Both
    early scans encounter them newest first. The stopped world keeps the
    tail live until this pass ends. New refs later enter at the head.
    """
    pcc_py_gc_minor_graph_lock()
    _target_directory_unlink_locked(wr)
    _unlink_raw(wr)
    if ptr_is_null(tail) != 0:
        global_store_ptr("py_weakref_late_head", wr)
    else:
        store_ptr(tail, _WEAKREF_NEXT, wr)
        store_ptr(wr, _WEAKREF_PREV, tail)
    pcc_py_gc_minor_graph_unlock()
    return wr


def _close_late_window() -> None:
    windows: int = load_i32(global_addr("pcc_weakref_late_windows"), 0)
    if windows > 0:
        store_i32(global_addr("pcc_weakref_late_windows"), 0, windows - 1)


@c_abi_export("py_weakref_run_queued_callbacks")
def py_weakref_run_queued_callbacks(pending_cell, gc0: int) -> None:
    """Run and drop a queue a py_weakref_queue_*_candidates pass filled.

    The collector calls this with the world running: a callback is user code
    and may wait for a lock a parked thread holds. Each counted hold keeps
    its ref alive until it ran. ``gc0`` is always 1 now that pcc has one
    collector; item 2 (d) U13 removes it with the collector selector.
    """
    pending = load_ptr(pending_cell, 0)
    store_ptr(pending_cell, 0, null())
    store_ptr(pending_cell, 8, null())
    _run_callback_queue(pending)


@c_abi_export("py_weakref_invalidate_gc0_candidates")
def py_weakref_invalidate_gc0_candidates() -> int:
    """py_weakref_queue_gc0_candidates, then its callbacks at once."""
    pending_cell = stack_alloc(16)
    store_ptr(pending_cell, 0, null())
    store_ptr(pending_cell, 8, null())
    count: int = py_weakref_queue_gc0_candidates(pending_cell)
    if count < 0:
        return count
    py_weakref_run_queued_callbacks(pending_cell, 1)
    return count


@c_abi_export("py_weakref_queue_gc0_candidates")
def py_weakref_queue_gc0_candidates(pending_cell) -> int:
    """GC0's early pass over its unreachable batch (CPython handle_weakrefs).

    The collector owns the stopped world and the materialized tracking table.
    A ref with a callback loses its target now; a live one (not itself in
    the batch) has its callback queued in ``pending_cell`` (head @0, tail @8,
    both null on entry) after every such target is cleared, for
    py_weakref_run_queued_callbacks. Every hold is prepared before any target
    is cleared, so allocation failure leaves no partial invalidation. A ref
    without a callback keeps its target through finalizers: it moves to the
    late list for py_weakref_clear_gc0_candidates. This opens a weak window,
    which that late clear closes.
    """
    if pcc_thread_owns_stopped_world() == 0:
        pcc_platform_abort()
        return -1
    tail = _open_late_window()
    count: int = 0
    wr = global_load_ptr("py_weakref_head")
    while ptr_is_null(wr) == 0:
        nxt = load_ptr(wr, _WEAKREF_NEXT)
        target = load_ptr(wr, _WEAKREF_TARGET)
        if (ptr_is_null(target) == 0 and is_tagged_int(target) == 0
                and pcc_gc_backend0_is_weak_candidate(target) != 0):
            if ptr_is_null(load_ptr(wr, _WEAKREF_CALLBACK)) != 0:
                tail = _defer_weakref(wr, tail)
            elif (pcc_gc_backend0_is_weak_candidate(_stands_for(wr)) == 0
                    and _callback_can_run(wr) != 0):
                if _queue_callback_hold(wr, pending_cell) != 0:
                    return -1
                count += 1
        wr = nxt
    # Only refs with callbacks to batch targets remain to clear here.
    wr = global_load_ptr("py_weakref_head")
    while ptr_is_null(wr) == 0:
        target = load_ptr(wr, _WEAKREF_TARGET)
        if (ptr_is_null(target) == 0 and is_tagged_int(target) == 0
                and pcc_gc_backend0_is_weak_candidate(target) != 0):
            store_ptr(wr, _WEAKREF_TARGET, null())
            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)
        wr = load_ptr(wr, _WEAKREF_NEXT)
    return count


@c_abi_export("py_weakref_queue_gc0_batch")
def py_weakref_queue_gc0_batch(pending_cell, nodes, count: int) -> int:
    """py_weakref_queue_gc0_candidates over the batch's own refs.

    ``nodes`` holds the collection's ``count`` batch nodes (object @0). A
    batch object without PY_FLAG_WEAK_REFERENCED has no ref; a marked one
    names its refs on the ordinary list through the target directory. Each
    ref gets exactly the treatment of the full-list pass, without walking
    every live weakref on each collection. As CPython's handle_weakrefs
    visits each unreachable object's weaklist, callbacks queue per object in
    batch order. Without the directory this is the full-list pass.
    """
    if _target_directory_available() == 0:
        return py_weakref_queue_gc0_candidates(pending_cell)
    if pcc_thread_owns_stopped_world() == 0:
        pcc_platform_abort()
        return -1
    tail = _open_late_window()
    queued: int = 0
    i: int = 0
    while i < count:
        node = load_ptr(nodes, i * 8)
        i += 1
        if ptr_is_null(node) != 0:
            continue
        target = load_ptr(node, 0)
        if (ptr_is_null(target) != 0 or is_tagged_int(target) != 0
                or (load_i32(target, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_WEAK_REFERENCED) == 0
                or pcc_gc_backend0_is_weak_candidate(target) == 0):
            continue
        entry = _target_directory_head(target)
        while ptr_is_null(entry) == 0:
            nxt = load_ptr(entry, _DIR_NEXT)  # Deferring frees this record.
            wr = load_ptr(entry, _DIR_REF)
            if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0:
                if ptr_is_null(load_ptr(wr, _WEAKREF_CALLBACK)) != 0:
                    tail = _defer_weakref(wr, tail)
                elif (pcc_gc_backend0_is_weak_candidate(_stands_for(wr)) == 0
                        and _callback_can_run(wr) != 0):
                    if _queue_callback_hold(wr, pending_cell) != 0:
                        return -1
                    queued += 1
            entry = nxt
    # Every hold exists; only refs with callbacks to batch targets remain.
    i = 0
    while i < count:
        node = load_ptr(nodes, i * 8)
        i += 1
        if ptr_is_null(node) != 0:
            continue
        target = load_ptr(node, 0)
        if (ptr_is_null(target) != 0 or is_tagged_int(target) != 0
                or (load_i32(target, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_WEAK_REFERENCED) == 0
                or pcc_gc_backend0_is_weak_candidate(target) == 0):
            continue
        _gc0_clear_entries(_target_directory_head(target), target)
    return queued


def _restore_late_refs(head, tail) -> None:
    """Prepend the intact late chain and restore its directory records.

    Insert directory records oldest first because each insertion prepends.
    If the directory retires, the list already has the same callback order.
    """
    pcc_py_gc_minor_graph_lock()
    _invalidate_layer_snapshot()
    old = global_load_ptr("py_weakref_head")
    store_ptr(tail, _WEAKREF_NEXT, old)
    if ptr_is_null(old) == 0:
        store_ptr(old, _WEAKREF_PREV, tail)
    global_store_ptr("py_weakref_head", head)
    global_store_ptr("py_weakref_late_head", null())
    if _target_directory_available() != 0:
        wr = tail
        while ptr_is_null(wr) == 0:
            _target_directory_link_locked(wr)
            wr = load_ptr(wr, _WEAKREF_PREV)
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("pcc_weakref_clear_gc0_late_targets")
def _clear_gc0_late_targets(head, tail_out) -> int:
    count: int = 0
    tail = null()
    wr = head
    while ptr_is_null(wr) == 0:
        target = load_ptr(wr, _WEAKREF_TARGET)
        if (ptr_is_null(target) == 0 and is_tagged_int(target) == 0
                and pcc_gc_backend0_is_weak_candidate(target) != 0):
            store_ptr(wr, _WEAKREF_TARGET, null())
            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)
            count += 1
        tail = wr
        wr = load_ptr(wr, _WEAKREF_NEXT)
    if ptr_is_null(tail_out) == 0:
        store_ptr(tail_out, 0, tail)
    return count


@c_abi_export("py_weakref_clear_gc0_candidates_open")
def py_weakref_clear_gc0_candidates_open() -> int:
    """Clear late refs to the current dead batch but keep its window open.

    A genuine tp_clear can run arbitrary code with the world resumed.
    Newly created refs still enter the late list until the final verdict.
    No weak callback or counted drop is performed by this stopped cut.
    """
    if pcc_thread_owns_stopped_world() == 0 or load_i32(global_addr("pcc_weakref_late_windows"), 0) <= 0:
        pcc_platform_abort()
        return -1
    return _clear_gc0_late_targets(global_load_ptr("py_weakref_late_head"), null())


@c_abi_export("py_weakref_clear_gc0_candidates")
def py_weakref_clear_gc0_candidates() -> int:
    """GC0's final late clear: settle the late list and close the weak window.

    After finalizers the collector re-arms the still-dead part of its batch.
    A late-list ref to a re-armed target is cleared silently. Every late
    ref then returns to the ordinary list, including any created by a
    value-only extension clear callback while the late window stayed open.
    """
    if pcc_thread_owns_stopped_world() == 0:
        pcc_platform_abort()
        return -1
    head = global_load_ptr("py_weakref_late_head")
    tail_cell = stack_alloc(8)
    count: int = _clear_gc0_late_targets(head, tail_cell)
    if ptr_is_null(head) == 0:
        _restore_late_refs(head, load_ptr(tail_cell, 0))
    _close_late_window()
    return count


def _gc0_hold_target_callbacks(wr, target, pending_cell) -> None:
    while ptr_is_null(wr) == 0:
        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0 and _callback_can_run(wr) != 0:
            if _queue_callback_hold(wr, pending_cell) != 0:
                return
        wr = load_ptr(wr, _WEAKREF_NEXT)


def _gc0_clear_target(wr, target) -> None:
    while ptr_is_null(wr) == 0:
        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0:
            store_ptr(wr, _WEAKREF_TARGET, null())
            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)
        wr = load_ptr(wr, _WEAKREF_NEXT)


def _gc0_hold_entry_callbacks(entry, target, pending_cell) -> None:
    """_gc0_hold_target_callbacks over one target's directory records."""
    while ptr_is_null(entry) == 0:
        wr = load_ptr(entry, _DIR_REF)
        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0 and _callback_can_run(wr) != 0:
            if _queue_callback_hold(wr, pending_cell) != 0:
                return
        entry = load_ptr(entry, _DIR_NEXT)


def _gc0_clear_entries(entry, target) -> None:
    """_gc0_clear_target over one target's directory records."""
    while ptr_is_null(entry) == 0:
        wr = load_ptr(entry, _DIR_REF)
        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0:
            store_ptr(wr, _WEAKREF_TARGET, null())
            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)
        entry = load_ptr(entry, _DIR_NEXT)


def _weakref_invalidate_gc0_target(target) -> None:
    """A terminal target clears all its refs before any callback.

    Callbacks may drop other weakrefs or replace the global chain. Prepare
    counted holds before clearing targets, then use only that fixed queue
    once user code can run, after the graph lock is released. The one
    collector never moves these owned weakrefs. The directory names this
    target's refs on the ordinary list in that list's order; a death inside
    an open weak window also finds refs on the late list. Without the
    directory both lists are walked.
    """
    pending_cell = stack_alloc(16)
    store_ptr(pending_cell, 0, null())
    store_ptr(pending_cell, 8, null())
    pcc_py_gc_minor_graph_lock()
    late = global_load_ptr("py_weakref_late_head")
    # Only callback-free refs can move to the late list. All callbacks
    # found there were registered more recently than the ordinary ones.
    _gc0_hold_target_callbacks(late, target, pending_cell)
    if _target_directory_available() != 0:
        entry = _target_directory_head(target)
        _gc0_hold_entry_callbacks(entry, target, pending_cell)
        _gc0_clear_entries(entry, target)
        _target_directory_drop_locked(target)
    else:
        _gc0_hold_target_callbacks(global_load_ptr("py_weakref_head"), target, pending_cell)
        _gc0_clear_target(global_load_ptr("py_weakref_head"), target)
    _gc0_clear_target(late, target)
    pending = load_ptr(pending_cell, 0)
    _detach_terminal_callbacks(pending)
    pcc_py_gc_minor_graph_unlock()
    _run_callback_queue(pending)


@c_abi_export("py_weakref_invalidate")
def py_weakref_invalidate(target) -> None:
    if ptr_is_null(target) != 0:
        return
    if is_tagged_int(target) != 0:
        return
    # py_weakref_new sets the bit before any ref to this target exists. A
    # death without it has no ref to clear (CPython: an empty weaklist).
    if (load_i32(target, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_WEAK_REFERENCED) == 0:
        return
    _weakref_invalidate_gc0_target(target)


@c_abi_export("py_weakref_disown")
def py_weakref_disown(wr) -> None:
    """The instance that ``wr`` stands for is being freed: nobody can find
    ``wr`` any more, even if its own release comes later."""
    _unlink(wr)
    store_ptr(wr, _WEAKREF_OWNER, null())


@c_abi_export("py_weakref_is_owned")
def py_weakref_is_owned(wr) -> int:
    """Whether a weakref object is the payload of another object."""
    return 0 if ptr_is_null(load_ptr(wr, _WEAKREF_OWNER)) != 0 else 1


@c_abi_export("py_dealloc_weakref")
def py_dealloc_weakref(ref) -> None:
    if ptr_is_null(ref) != 0:
        return
    _unlink(ref)
    pcc_diagnostics_runtime_log_event_code(4, 4, 0, 0, ref)
    callback = pcc_gc_load_ptr(ref, ptr_add(ref, 24))
    if ptr_is_null(callback) == 0:
        py_decref(callback)
    pcc_gc_free_object_memory(ref)
