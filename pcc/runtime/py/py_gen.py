"""pcc-Python runtime ported from the removed C file py_gen.c."""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYLISTOBJECT_CAPACITY_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYLISTOBJECT_SIZE,
    PYGENOBJECT_CODE_OFFSET,
    PYINLINEGENOBJECT_LENGTH_OFFSET,
    PYINLINEGENOBJECT_ITEMS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PY_FLAG_GEN_SOURCE,
    PY_FLAG_GEN_INLINE_FRAME,
    PY_FLAG_LIST_GENERATOR_FRAME,
    PY_TYPE_COROUTINE,
    PY_TYPE_GEN,
    PY_TYPE_LIST,
)


from pcc.extern import extern, c_abi_export, c_int32, c_ptr, c_int64, c_void
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    define_global_i32,
    define_thread_local_ptr_null,
    memset,
    call_ptr2,
    cstr,
    global_load_ptr,
    global_addr,
    global_store_ptr,
    function_addr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)

py_incref   = extern("py_incref",   (c_ptr,),         c_void)
py_decref   = extern("py_decref",   (c_ptr,),         c_void)
py_exc_new  = extern("py_exc_new",  (c_int64, c_ptr), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_raise    = extern("py_raise",    (c_ptr,),         c_void)
# py_raise increfs the exception it stores, so a caller that created it still
# owns a reference.  py_raise_owned raises and releases that reference.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_coroutine_run = extern("py_coroutine_run", (c_ptr,), c_ptr)
py_coroutine_never_awaited = extern("py_coroutine_never_awaited", (c_ptr,), c_int64)
py_coroutine_warn_never_awaited = extern("py_coroutine_warn_never_awaited", (c_ptr,), c_void)
py_coroutine_send = extern("py_coroutine_send", (c_ptr, c_ptr, c_ptr), c_ptr)
py_await_step = extern("py_await_step", (c_ptr, c_ptr, c_ptr), c_ptr)
py_recursion_enter = extern("py_recursion_enter", (c_ptr, c_ptr), c_int64)
py_recursion_leave = extern("py_recursion_leave", (c_ptr, c_int64), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_err_report_unraisable = extern("py_err_report_unraisable", (c_ptr, c_ptr), c_void)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
py_clear_exception   = extern("py_clear_exception",   (), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches       = extern("py_exc_matches",       (c_ptr, c_ptr), c_int64)
py_stop_iteration_value   = extern("py_stop_iteration_value",   (c_ptr,),       c_ptr)
py_gc_track          = extern("py_gc_track",          (c_ptr,),         c_void)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)
pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)
pcc_gc_alloc         = extern("pcc_gc_alloc",         (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_share_run = extern("pcc_gc_share_run", (c_ptr, c_int64, c_int64, c_ptr), c_void)
pcc_gc_load_ptr      = extern("pcc_gc_load_ptr",      (c_ptr, c_ptr), c_ptr)


def _frame_list_raw(frame) -> int:
    """Raw list cells belong only to a compiler-private fixed frame.

    The full collector recognizes the construction flag and visits these
    cells only while stopped. Ordinary lists stay on the synchronized ABI.
    """
    if load_i32(frame, 8) != PY_TYPE_LIST:
        return 0
    return 1 if (atomic_load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET, "acquire") & PY_FLAG_LIST_GENERATOR_FRAME) != 0 else 0
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
pcc_gc_store_ptr     = extern("pcc_gc_store_ptr",     (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_root    = extern("pcc_gc_store_root",    (c_ptr, c_ptr), c_void)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
py_exc_set_context = extern("py_exc_set_context", (c_ptr, c_ptr), c_void)
py_exc_set_cause = extern("py_exc_set_cause", (c_ptr, c_ptr), c_void)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)

py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_set = extern("py_list_set", (c_ptr, c_int64, c_ptr), c_void)
pcc_gc_retain_known = extern("pcc_gc_retain_known", (c_ptr,), c_ptr)
pcc_gc_release_known = extern("pcc_gc_release_known", (c_ptr,), c_void)
pcc_diagnostics_runtime_log_event_code = extern("pcc_diagnostics_runtime_log_event_code", (c_int32, c_int32, c_int64, c_int64, c_ptr), c_void)


pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_frame_enter_local = extern("pcc_gc_frame_enter_local", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave_local = extern("pcc_gc_frame_leave_local", (c_ptr,), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
define_global_i32("pcc_gen_sync_frame_map", 5)

_GEN_FRAME_FACTORY_VALUE = 0
_GEN_FRAME_FACTORY_ERROR = 1
_GEN_FRAME_FACTORY_SLOT_COUNT = 2
define_global_i32("pcc_gen_frame_factory_map", _GEN_FRAME_FACTORY_SLOT_COUNT)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
_GEN_INLINE_OWNER = 0
_GEN_INLINE_VALUE = 8
_GEN_INLINE_BORROWED_BYTES = 16


@c_abi_export("py_gen_frame_get")
def py_gen_frame_get(frame, index: int):
    """NEW ref from a compiler-private, fixed-size managed-object frame."""
    if ptr_is_null(frame) != 0:
        return py_list_get(frame, index)
    if load_i32(frame, 8) == PY_TYPE_GEN and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
        if index < 0 or index >= load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET):
            return null()
        return pcc_gc_retain_known(load_ptr(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
    if _frame_list_raw(frame) == 0:
        return py_list_get(frame, index)
    if index < 0 or index >= load_i64(frame, PYLISTOBJECT_LENGTH_OFFSET):
        return py_list_get(frame, index)
    items = load_ptr(frame, PYLISTOBJECT_ITEMS_OFFSET)
    return pcc_gc_retain_known(load_ptr(items, index * C_POINTER_SIZE))


@c_abi_export("py_gen_frame_move")
def py_gen_frame_move(frame, index: int, slot, owned: int) -> None:
    """Save a local into its frame cell at a suspension.

    ``owned`` says the slot holds one counted reference. Then, on the fused
    collector (GC0) with a compiler-private inline frame, that reference
    moves into the cell and the slot is emptied: the copy's retain and the
    activation cleanup's release of the same value cancel. The caller clears
    its owned flag. Every other case stores a retained copy and, when owned,
    releases the slot as the cleanup would have.
    """
    value = load_ptr(slot, 0)
    if (owned != 0 and ptr_is_null(frame) == 0
            and load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0
            and load_i32(frame, 8) == PY_TYPE_GEN
            and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0
            and index >= 0 and index < load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)):
        cell = ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        old = load_ptr(cell, 0)
        store_ptr(cell, 0, value)
        store_ptr(slot, 0, null())
        if ptr_is_null(old) != 0:
            # The resumption took what the cell had.
            return
        if ptr_eq(old, value) == 0:
            pcc_gc_release_known(old)
        else:
            # The cell already named this object with its own reference:
            # the slot's reference is the surplus one.
            pcc_gc_release_known(value)
        return
    if (owned == 0 and ptr_is_null(value) != 0 and ptr_is_null(frame) == 0
            and load_i32(frame, 8) == PY_TYPE_GEN
            and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0
            and index >= 0 and index < load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)
            and ptr_is_null(load_ptr(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)) != 0):
        # An operand without a value, and its cell is empty already.
        return
    py_gen_frame_set(frame, index, value)
    if owned != 0:
        pcc_gc_store_root(slot, null())


@c_abi_export("py_gen_frame_take")
def py_gen_frame_take(frame, index: int):
    """Move the owner out of a compiler-private frame cell, emptying it.

    A running generator owns its locals and operand roots in its own rooted
    slots; the frame holds them only while it is suspended. Copying them out
    on resume kept every saved value alive until the next suspension or
    completion, after the function had already rebound or dropped it.
    """
    if ptr_is_null(frame) != 0:
        return py_list_get(frame, index)
    if load_i32(frame, 8) == PY_TYPE_GEN and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
        if index < 0 or index >= load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET):
            return null()
        slot = ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        value = load_ptr(slot, 0)
        store_ptr(slot, 0, null())
        return value
    if _frame_list_raw(frame) == 0:
        # Fuse only the count-free moving case. Counted, logging and
        # provenance modes keep the original callback/diagnostic ordering.
        value = py_list_get(frame, index)
        py_list_set(frame, index, null())
        return value
    # The counted owner moves out: storing NULL owes no barrier.
    if index < 0 or index >= load_i64(frame, PYLISTOBJECT_LENGTH_OFFSET):
        return py_list_get(frame, index)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, 0, 0, frame)
    items = load_ptr(frame, PYLISTOBJECT_ITEMS_OFFSET)
    slot = ptr_add(items, index * C_POINTER_SIZE)
    value = load_ptr(slot, 0)
    store_ptr(slot, 0, null())
    return value


@c_abi_export("py_gen_frame_cells")
def py_gen_frame_cells(frame, count: int):
    """The cells of an inline frame that has ``count`` of them, else NULL.

    A resumed body moves its locals out of them and back itself, as
    py_gen_frame_take and py_gen_frame_move do for one.
    """
    if (ptr_is_null(frame) != 0 or load_i32(global_addr("pcc_gc_refcount_atomic"), 0) == 0
            or load_i32(frame, 8) != PY_TYPE_GEN
            or (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) == 0
            or count > load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)):
        return null()
    return ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET)


_GEN_FRAME_GROUP_MAX = 16


def _inline_frame_cells(frame, start: int, count: int):
    """The first of ``count`` cells of an inline frame, or NULL when they are
    not 2 to 16 cells of one."""
    if ptr_is_null(frame) != 0 or is_tagged_int(frame) != 0:
        return null()
    if load_i32(frame, 8) != PY_TYPE_GEN or (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) == 0:
        return null()
    if start < 0 or count < 2 or count > _GEN_FRAME_GROUP_MAX:
        return null()
    if start > load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET) - count:
        return null()
    return ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + start * C_POINTER_SIZE)


@c_abi_export("py_gen_frame_take_group")
def py_gen_frame_take_group(frame, start: int, count: int, outputs) -> int:
    """Move the owners out of consecutive cells, as py_gen_frame_take does
    one. 0 moved none: the caller reloads its frame and takes them singly.

    Each value reaches its rooted, empty output before its cell is emptied,
    so a marker always finds it in one of the two.
    """
    cells = _inline_frame_cells(frame, start, count)
    if ptr_is_null(cells) != 0 or ptr_is_null(outputs) != 0:
        return 0
    offset: int = 0
    end: int = count * C_POINTER_SIZE
    while offset < end:
        store_ptr(outputs, offset, load_ptr(cells, offset))
        store_ptr(cells, offset, null())
        offset = offset + C_POINTER_SIZE
    return 1


@c_abi_export("py_gen_frame_clear_group")
def py_gen_frame_clear_group(frame, start: int, count: int) -> int:
    """Store None in consecutive cells that own nothing: NULL, a tagged int
    or None. 0 changed none, because a cell owns an object: the caller
    clears them singly, in the order that runs their finalizers.
    """
    cells = _inline_frame_cells(frame, start, count)
    if ptr_is_null(cells) != 0:
        return 0
    none = global_load_ptr("py_None")
    offset: int = 0
    end: int = count * C_POINTER_SIZE
    while offset < end:
        held = load_ptr(cells, offset)
        if ptr_is_null(held) == 0 and is_tagged_int(held) == 0 and ptr_eq(held, none) == 0:
            return 0
        offset = offset + C_POINTER_SIZE
    offset = 0
    while offset < end:
        store_ptr(cells, offset, none)
        offset = offset + C_POINTER_SIZE
    return 1


@c_abi_export("py_gen_frame_empty_from")
def py_gen_frame_empty_from(frame, start: int) -> None:
    """Empty the cells from ``start`` on in a frame its factory just made.

    A new frame is filled with None, which is what an unbound local reads.
    An operand cell has to be empty instead: NULL is no result yet.
    """
    length: int = py_gen_frame_len(frame)
    index: int = start
    if ptr_is_null(frame) == 0 and load_i32(frame, 8) == PY_TYPE_GEN:
        # The factory's None owns nothing.
        while index < length:
            store_ptr(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE, null())
            index = index + 1
        return
    while index < length:
        py_gen_frame_set(frame, index, null())
        index = index + 1


@c_abi_export("py_gen_frame_set")
def py_gen_frame_set(frame, index: int, value) -> None:
    """Retaining frame store; caller keeps the private frame alive.

    Its slots contain only Python objects, tagged values or NULL, and the
    store needs no barrier. Publication precedes old-value finalization
    exactly as in py_list_set.
    """
    if ptr_is_null(frame) != 0:
        py_list_set(frame, index, value)
        return
    if load_i32(frame, 8) == PY_TYPE_GEN and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
        if index < 0 or index >= load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET):
            return
        slot = ptr_add(frame, PYINLINEGENOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        old = load_ptr(slot, 0)
        if ptr_eq(old, value) != 0:
            return
        pcc_gc_retain_known(value)
        store_ptr(slot, 0, value)
        pcc_gc_release_known(old)
        return
    if _frame_list_raw(frame) == 0:
        py_list_set(frame, index, value)
        return
    if index < 0 or index >= load_i64(frame, PYLISTOBJECT_LENGTH_OFFSET):
        py_list_set(frame, index, value)
        return
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, 0, 0, frame)
    items = load_ptr(frame, PYLISTOBJECT_ITEMS_OFFSET)
    slot = ptr_add(items, index * C_POINTER_SIZE)
    old = load_ptr(slot, 0)
    if ptr_eq(old, value) != 0:
        return
    pcc_gc_retain_known(value)
    store_ptr(slot, 0, value)
    pcc_gc_release_known(old)


@c_abi_export("py_gen_frame_len")
def py_gen_frame_len(frame) -> int:
    if ptr_is_null(frame) == 0 and is_tagged_int(frame) == 0:
        if load_i32(frame, 8) == PY_TYPE_GEN and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
            return load_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET)
    return py_list_len(frame)


def _require_result(result, helper_name, message):
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper_name, message)
    return result


def _gen_frame_factory_finish(slots, success: i64):
    value_slot = ptr_add(slots, _GEN_FRAME_FACTORY_VALUE * C_POINTER_SIZE)
    error_slot = ptr_add(slots, _GEN_FRAME_FACTORY_ERROR * C_POINTER_SIZE)
    if success == 0:
        py_tls_exc_swap_slot(error_slot)
        pcc_gc_store_root(value_slot, null())
        py_clear_exception()
        py_tls_exc_swap_slot(error_slot)
        pcc_gc_frame_leave_local(slots)
        return null()
    # Bridge the terminal raw ABI with the slot transfer of ordinary list
    # construction. The owning slot keeps the frame through every
    # allocation, poll and initialization operation above this point.
    pcc_gc_frame_leave_local(slots)
    return pcc_gc_take_slot(value_slot)


def _gen_frame_factory_oom(slots, message):
    if ptr_is_null(py_current_exception()):
        py_raise_owned(py_exc_new(19, message))
    return _gen_frame_factory_finish(slots, 0)


@c_abi_export("py_gen_frame_new")
def py_gen_frame_new(slot_count: i64):
    """Construct the compiler's fixed-size list frame before publishing it."""
    if slot_count < 0 or slot_count > 134217728:
        return _require_result(null(), cstr("py_gen_frame_new"), cstr("invalid generator frame size"))
    slots = stack_alloc(_GEN_FRAME_FACTORY_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _GEN_FRAME_FACTORY_SLOT_COUNT * C_POINTER_SIZE)
    # These two roots belong to this native activation, not the persistent
    # generator frame being built. Local registration publishes them before
    # any allocation/park and the shared finish helper retires both exits.
    pcc_gc_frame_enter_local(global_addr("pcc_gen_frame_factory_map"), slots)
    value_slot = ptr_add(slots, _GEN_FRAME_FACTORY_VALUE * C_POINTER_SIZE)
    store_ptr(value_slot, 0, pcc_gc_alloc(PYLISTOBJECT_SIZE, PY_TYPE_LIST, PY_FLAG_LIST_GENERATOR_FRAME))
    if ptr_is_null(load_ptr(value_slot, 0)):
        return _gen_frame_factory_oom(slots, cstr("generator frame allocation failed"))
    frame = load_ptr(value_slot, 0)
    capacity: i64 = slot_count
    if capacity < 4:
        capacity = 4
    store_i64(frame, PYLISTOBJECT_LENGTH_OFFSET, 0)
    store_i64(frame, PYLISTOBJECT_CAPACITY_OFFSET, capacity)
    store_ptr(frame, PYLISTOBJECT_ITEMS_OFFSET, null())
    slot_bytes: i64 = i64(C_POINTER_SIZE)
    items = malloc(capacity * slot_bytes)
    if ptr_is_null(items):
        return _gen_frame_factory_oom(slots, cstr("generator frame slots allocation failed"))
    frame = load_ptr(value_slot, 0)
    store_ptr(frame, PYLISTOBJECT_ITEMS_OFFSET, items)
    none = global_load_ptr("py_None")
    # This index describes bounded ABI storage, not a Python integer value.
    index: i64 = 0
    # None is immortal. Fill the unpublished frame without retain/release or
    # growth; subsequent argument/local stores use the ordinary list barriers.
    while index < slot_count:
        store_ptr(items, index * slot_bytes, none)
        index += 1
    store_i64(frame, PYLISTOBJECT_LENGTH_OFFSET, slot_count)
    py_gc_track(frame)
    return _gen_frame_factory_finish(slots, 1)


@c_abi_export("py_gen_inline_frame_new")
def py_gen_inline_frame_new(slot_count: i64):
    """Coallocate a GC0 generator and its compiler-private fixed frame.

    The frame view is the generator itself, never an interior pointer or an
    owning self edge. Other collectors retain their established list layout.
    py_gen_from_inline_frame installs the resume function and acquires the caller's
    result owner.
    """
    if slot_count < 0 or slot_count > 134217728:
        return _require_result(null(), cstr("py_gen_inline_frame_new"), cstr("invalid generator frame size"))
    slots = stack_alloc(_GEN_FRAME_FACTORY_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _GEN_FRAME_FACTORY_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter_local(global_addr("pcc_gen_frame_factory_map"), slots)
    value_slot = ptr_add(slots, _GEN_FRAME_FACTORY_VALUE * C_POINTER_SIZE)
    items_offset: i64 = i64(PYINLINEGENOBJECT_ITEMS_OFFSET)
    slot_stride: i64 = i64(C_POINTER_SIZE)
    size: i64 = items_offset + slot_count * slot_stride
    store_ptr(value_slot, 0, pcc_gc_alloc(size, PY_TYPE_GEN, PY_FLAG_GEN_INLINE_FRAME))
    if ptr_is_null(load_ptr(value_slot, 0)):
        return _gen_frame_factory_oom(slots, cstr("inline generator allocation failed"))
    gen = load_ptr(value_slot, 0)
    store_ptr(gen, 16, null())
    store_ptr(gen, 24, null())
    store_i64(gen, 32, 0)
    store_i64(gen, 40, 0)
    store_ptr(gen, 48, global_load_ptr("py_None"))
    store_ptr(gen, PYGENOBJECT_CODE_OFFSET, null())
    store_i64(gen, PYINLINEGENOBJECT_LENGTH_OFFSET, 0)
    none = global_load_ptr("py_None")
    index: i64 = 0
    while index < slot_count:
        store_ptr(gen, items_offset + index * slot_stride, none)
        index += 1
    store_i64(gen, PYINLINEGENOBJECT_LENGTH_OFFSET, slot_count)
    py_gc_track(gen)
    return _gen_frame_factory_finish(slots, 1)

@c_abi_export("py_gen_inline_frame_new_sized")
def py_gen_inline_frame_new_sized(slot_count: i64, scalar_words: i64):
    """Reserve a private scalar suffix in addition to the traced frame prefix."""
    if (
        slot_count < 0 or scalar_words < 0 or scalar_words > 134217728
        or slot_count > 134217728 - scalar_words
    ):
        return _require_result(null(), cstr("py_gen_inline_frame_new_sized"), cstr("invalid generator frame size"))
    # The owned object ABI has eight-byte slots. The ordinary constructor
    # initializes the whole allocation with immortal None and owns no extra
    # element references. Shorten the traced prefix before the caller can
    # store any native bits or publish this generator.
    frame = py_gen_inline_frame_new(slot_count + scalar_words)
    if ptr_is_null(frame) == 0:
        store_i64(frame, PYINLINEGENOBJECT_LENGTH_OFFSET, slot_count)
    return frame


@c_abi_export("py_gen_frame_save")
def py_gen_frame_save(frame, slot_addresses, slot_count: int) -> int:
    """Batch one GC0 save; other collectors keep the ordinary setter path."""
    if ptr_is_null(frame) or ptr_is_null(slot_addresses):
        return 0
    if slot_count < 0 or pcc_gc_pointer_is_managed(frame) == 0:
        return 0
    if _frame_list_raw(frame) == 0:
        return 0
    capacity: int = load_i64(frame, PYLISTOBJECT_CAPACITY_OFFSET)
    if load_i64(frame, PYLISTOBJECT_LENGTH_OFFSET) != slot_count:
        return 0
    if capacity < slot_count or capacity > 134217728:
        return 0
    items = load_ptr(frame, PYLISTOBJECT_ITEMS_OFFSET)
    if ptr_is_null(items):
        return 0
    index: int = 0
    while index < slot_count:
        source_slot = load_ptr(slot_addresses, index * C_POINTER_SIZE)
        value = pcc_gc_load_ptr(null(), source_slot)
        pcc_gc_store_ptr(frame, ptr_add(items, index * C_POINTER_SIZE), value)
        index += 1
    return 1


@c_abi_export("py_gen_make")
def py_gen_make(arguments, shape: int, resume, descriptor, flags: int):
    """A NEW generator of a function whose parameters are all objects.

    ``shape`` has three numbers: in bits 0 to 19 how many ``arguments`` there
    are, which fill the first cells of the frame, in bits 20 to 39 the cell
    before which the others have None, an unbound local, and above that the
    number of cells. The last ones are operands, which are NULL while they have
    no value. The caller keeps the arguments: each cell gets an owner of its
    own. Nobody else has the new object yet. pcc/proof/frame_cells.py.
    """
    given: int = shape & 0xFFFFF
    bound: int = (shape >> 20) & 0xFFFFF
    count: int = shape >> 40
    gen = pcc_gc_alloc(PYINLINEGENOBJECT_ITEMS_OFFSET + count * C_POINTER_SIZE, PY_TYPE_GEN, PY_FLAG_GEN_INLINE_FRAME | flags)
    if ptr_is_null(gen) != 0:
        if ptr_is_null(py_current_exception()) != 0:
            py_raise_owned(py_exc_new(19, cstr("generator allocation failed")))
        return null()
    none = global_load_ptr("py_None")
    store_ptr(gen, 16, resume)
    store_ptr(gen, 24, null())
    store_i64(gen, 32, 0)
    store_i64(gen, 40, 0)
    store_ptr(gen, 48, none)
    store_ptr(gen, PYGENOBJECT_CODE_OFFSET, descriptor)
    store_i64(gen, PYINLINEGENOBJECT_LENGTH_OFFSET, 0)
    cells = ptr_add(gen, PYINLINEGENOBJECT_ITEMS_OFFSET)
    pcc_gc_share_run(arguments, given, 1, cells)
    index: int = given
    while index < bound:
        store_ptr(cells, index * C_POINTER_SIZE, none)
        index = index + 1
    while index < count:
        store_ptr(cells, index * C_POINTER_SIZE, null())
        index = index + 1
    store_i64(gen, PYINLINEGENOBJECT_LENGTH_OFFSET, count)
    py_gc_track(gen)
    return gen


@c_abi_export("py_gen_from_inline_frame")
def py_gen_from_inline_frame(resume, frame):
    """Finish the compiler's private inline-frame construction, never arbitrary data."""
    if ptr_is_null(resume) == 0 and ptr_is_null(frame) == 0 and is_tagged_int(frame) == 0:
        if load_i32(frame, 8) == PY_TYPE_GEN and (load_i32(frame, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
            if ptr_is_null(load_ptr(frame, 16)) != 0:
                store_ptr(frame, 16, resume)
                return pcc_gc_retain_known(frame)
    return py_gen_new(resume, frame)


@c_abi_export("py_gen_set_code")
def py_gen_set_code(gen, descriptor) -> None:
    """Record the static descriptor of the generator function (py_code_object).

    The compiler calls this on the generator it just made; a failed
    construction (NULL) is left alone.
    """
    if ptr_is_null(gen) == 0 and is_tagged_int(gen) == 0 and load_i32(gen, 8) == PY_TYPE_GEN:
        store_ptr(gen, PYGENOBJECT_CODE_OFFSET, descriptor)


@c_abi_export("py_gen_code")
def py_gen_code(gen):
    """The static descriptor that py_gen_set_code recorded, or NULL. The body
    of a coroutine names that coroutine there (py_gen_shown)."""
    if (load_i64(gen, PYGENOBJECT_CODE_OFFSET) & 1) != 0:
        return null()
    return load_ptr(gen, PYGENOBJECT_CODE_OFFSET)


@c_abi_export("py_gen_qualname")
def py_gen_qualname(gen):
    """The generator function's __qualname__ as a C string, or NULL."""
    descriptor = py_gen_code(gen)
    if ptr_is_null(descriptor) != 0:
        return null()
    return load_ptr(descriptor, 16)


@c_abi_export("py_gen_new")
def py_gen_new(resume, frame):
    if ptr_is_null(resume) or ptr_is_null(frame):
        return _require_result(
            null(),
            cstr("py_gen_new"),
            cstr("generator construction received a NULL resume thunk or frame"),
        )
    g = pcc_gc_alloc(PYGENOBJECT_CODE_OFFSET + C_POINTER_SIZE, PY_TYPE_GEN, 0)
    if ptr_is_null(g):
        return _require_result(
            null(),
            cstr("pcc_gc_alloc"),
            cstr("generator construction could not allocate generator state"),
        )
    store_ptr(g, 16, resume)
    store_ptr(g, 24, null())
    store_i64(g, 32, 0)       # state
    store_i64(g, 40, 0)       # done
    store_ptr(g, 48, null())   # pending send value
    store_ptr(g, PYGENOBJECT_CODE_OFFSET, null())
    pcc_gc_store_ptr(g, ptr_add(g, 24), frame)
    pcc_gc_store_ptr(g, ptr_add(g, 48), global_load_ptr("py_None"))
    py_gc_track(g)
    return g


@c_abi_export("py_dealloc_gen")
def py_dealloc_gen(o) -> None:
    if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
        count: i64 = i64(load_i64(o, PYINLINEGENOBJECT_LENGTH_OFFSET))
        index: i64 = 0
        items_offset: i64 = i64(PYINLINEGENOBJECT_ITEMS_OFFSET)
        slot_stride: i64 = i64(C_POINTER_SIZE)
        while index < count:
            slot = ptr_add(o, items_offset + index * slot_stride)
            value = load_ptr(slot, 0)
            store_ptr(slot, 0, null())
            py_decref(value)
            index += 1
    frame = pcc_gc_load_ptr(o, ptr_add(o, 24))
    if not ptr_is_null(frame):
        py_decref(frame)
    send_value = pcc_gc_load_ptr(o, ptr_add(o, 48))
    if not ptr_is_null(send_value):
        py_decref(send_value)
    pcc_gc_free_object_memory(o)


def _gen_is_suspended(gen) -> int:
    """1 when ``gen`` started and is neither running nor finished."""
    return 1 if (load_i64(gen, 40) & 3) == 0 and load_i64(gen, 32) != 0 else 0


def _runs_code_at_its_end(gen) -> int:
    """1 when the end of ``gen``, a generator or a coroutine, calls Python:
    a suspended generator is closed, a coroutine that never started gets a
    warning. The body of one that started is a generator of its own."""
    if load_i32(gen, 8) == PY_TYPE_COROUTINE:
        return py_coroutine_never_awaited(gen)
    return _gen_is_suspended(gen)


@c_abi_export("py_gen_finalize")
def py_gen_finalize(gen) -> None:
    _gen_finalize_mode(gen, 1)


@c_abi_export("py_gen_finalize_pending")
def py_gen_finalize_pending(gen) -> int:
    """1 when _gen_finalize_mode would close ``gen`` (run user code), else 0.

    Reads only the generator's own words: a collector asks this in a stopped
    world to learn whether it must resume the world before finalizing.
    """
    if ptr_is_null(gen) or _runs_code_at_its_end(gen) == 0:
        return 0
    if (load_i32(gen, 12) & 4) != 0:
        return 0
    return 1


def _gen_finalize_mode(gen, invalidate_weakrefs: int) -> None:
    # An unstarted generator has not entered its try/finally body.
    if ptr_is_null(gen) or _runs_code_at_its_end(gen) == 0:
        return
    flags: int = load_i32(gen, 12)
    if (flags & 4) != 0:
        return
    store_i32(gen, 12, flags | 4)
    py_incref(gen)
    # Weak callbacks and close/finally can change reachability. A completed,
    # unstarted or already-finalized generator never reaches this boundary.
    atomic_rmw_i64("add", global_addr("pcc_gc_user_finalizer_runs"), 0, 1, "relaxed")
    if invalidate_weakrefs != 0:
        py_weakref_invalidate(gen)
    saved = py_current_exception()
    if ptr_is_null(saved) == 0:
        py_incref(saved)
    py_clear_exception()
    if load_i32(gen, 8) == PY_TYPE_COROUTINE:
        py_coroutine_warn_never_awaited(gen)
    else:
        closed = py_gen_close(gen)
        if ptr_is_null(closed) == 0:
            py_decref(closed)
        else:
            py_err_report_unraisable(cstr("Exception ignored while closing generator"), gen)
    # As with __del__, a cleanup error must not replace the caller's error.
    py_clear_exception()
    if ptr_is_null(saved) == 0:
        # Clearing TLS consumed its original owner. Transfer our saved owner
        # back without raising again, which would replace its implicit context
        # with the exception handled outside the finalizing frame.
        py_tls_exc_set(saved)
    py_decref(gen)


@c_abi_export("py_gen_finalize_from_dealloc")
def py_gen_finalize_from_dealloc(gen) -> int:
    if _runs_code_at_its_end(gen) == 0 or (load_i32(gen, 12) & 4) != 0:
        return 0
    # Keep a guard owner while close() borrows the zero-refcount generator.
    # Drop the guard with the shared counter primitive, avoiding recursive
    # deallocation before the outer terminal-refcount path has resumed.
    store_i32(gen, 12, load_i32(gen, 12) & ~524288)
    pcc_refcount_incref(gen)
    py_gen_finalize(gen)
    remaining: int = pcc_refcount_decref(gen)
    if remaining > 0:
        py_gc_track(gen)
        return 1
    store_i32(gen, 12, load_i32(gen, 12) | 524288)
    return 0


def _refuse_non_gen():
    py_raise_owned(py_exc_new(3, null()))
    return null()


def _checked_gen(gen):
    if ptr_is_null(gen) == 0 and is_tagged_int(gen) == 0 and load_i32(gen, 8) == PY_TYPE_GEN:
        return gen
    return _refuse_non_gen()


@c_abi_export("py_gen_set_may_park")
def py_gen_set_may_park(gen) -> None:
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return
    store_i32(gen, 12, load_i32(gen, 12) | 1048576)


@c_abi_export("py_gen_is_may_park")
def py_gen_is_may_park(gen) -> int:
    if ptr_is_null(gen) or is_tagged_int(gen):
        return 0
    if load_i32(gen, 8) != PY_TYPE_GEN:
        return 0
    return 1 if (load_i32(gen, 12) & 1048576) != 0 else 0


@c_abi_export("py_gen_is_continuation")
def py_gen_is_continuation(gen) -> int:
    if ptr_is_null(gen) or is_tagged_int(gen):
        return 0
    if load_i32(gen, 8) != PY_TYPE_GEN:
        return 0
    flags: int = load_i32(gen, 12)
    return 1 if (flags & 1048576) != 0 and (flags & PY_FLAG_GEN_SOURCE) == 0 else 0


def _set_send_value(gen, value) -> None:
    none = global_load_ptr("py_None")
    if ptr_is_null(value):
        value = none
    if ptr_eq(value, none) != 0 and ptr_eq(load_ptr(gen, 48), none) != 0:
        return
    pcc_gc_store_ptr(gen, ptr_add(gen, 48), value)


@c_abi_export("py_gen_state")
def py_gen_state(gen) -> int:
    if ptr_is_null(gen) != 0 or is_tagged_int(gen) != 0 or load_i32(gen, 8) != PY_TYPE_GEN:
        _refuse_non_gen()
        return -1
    state: int = load_i64(gen, 32)
    # A suspended coroutine may temporarily own raw throw arguments in its
    # traced send slot. Dispatch still targets the same positive resume index.
    # Above it are the bit of _gen_waits, the two numbers of
    # py_gen_delegate and py_gen_line, and the bit of _gen_resume.
    return (-state if state < 0 else state) & 0x1FFFFF


@c_abi_export("py_gen_line")
def py_gen_line(gen) -> int:
    """The line at which a generator is suspended, or 0."""
    state: int = load_i64(gen, 32)
    return ((-state if state < 0 else state) >> 42) & 0xFFFFF


@c_abi_export("py_gen_delegate")
def py_gen_delegate(gen):
    """NEW ref to the iterator that a suspended generator's ``yield from`` or
    ``await`` waits for, or NULL. The state word has one more than the index
    of the frame cell that holds it."""
    if (load_i64(gen, 40) & 3) != 0:
        return null()
    state: int = load_i64(gen, 32)
    cell: int = ((-state if state < 0 else state) >> 22) & 0xFFFFF
    if cell == 0:
        return null()
    frame = gen
    if (load_i32(gen, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) == 0:
        frame = pcc_gc_load_ptr(gen, ptr_add(gen, 24))
    return py_gen_frame_get(frame, cell - 1)


@c_abi_export("py_gen_set_state")
def py_gen_set_state(gen, state: int) -> None:
    if ptr_is_null(gen) != 0 or is_tagged_int(gen) != 0 or load_i32(gen, 8) != PY_TYPE_GEN:
        _refuse_non_gen()
        return
    store_i64(gen, 32, state)


@c_abi_export("py_gen_set_done")
def py_gen_set_done(gen) -> None:
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return
    # The running bit stays until the resume entry leaves the frame.
    atomic_rmw_i64("or", gen, 40, 1, "release")


@c_abi_export("py_gen_convert_stop")
def py_gen_convert_stop(coroutine: int) -> None:
    """Replace a StopIteration that leaves a generator's body (PEP 479).

    A caller would take it for the generator's own end. The RuntimeError that
    replaces it names it as its cause.
    """
    error = py_current_exception()
    if ptr_is_null(error) or py_exc_matches(error, py_exc_builtin_class(8)) == 0:
        return
    py_incref(error)
    py_clear_exception()
    if coroutine != 0:
        replaced = py_exc_new(7, cstr("coroutine raised StopIteration"))
    else:
        replaced = py_exc_new(7, cstr("generator raised StopIteration"))
    if ptr_is_null(replaced) == 0:
        py_exc_set_context(replaced, error)
        py_exc_set_cause(replaced, error)
        py_raise_owned(replaced)
    py_decref(error)


@c_abi_export("py_gen_is_done")
def py_gen_is_done(gen) -> int:
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return 1
    if (atomic_load_i64(gen, 40, "acquire") & 1) != 0:
        return 1
    return 0


# A driver that consumes a generator's return (py_gen_next_direct) names it
# here for the duration of one resume. Record: the target generator,
# then whether its return was delivered.
define_thread_local_ptr_null("pcc_tls_gen_direct_request")
_DIRECT_TARGET = 0
_DIRECT_DELIVERED = 8
_DIRECT_BYTES = 16


# Word 40 of a generator: bit 0 done, bit 1 running, bit 2 unwinding. An
# unwinding generator received the GeneratorExit of a cancelled virtual thread
# (py_gen_unwind); its cleanup may suspend, and its end is always GeneratorExit
# or the error the cleanup raised, never a value.
#
# Bit 3 accompanies the running bit during a step of a loop (py_gen_iter_next),
# which only asks whether there is another item. The end of the body then
# raises nothing. The step that set the bit clears it with the running bit, and
# only the body it runs reads it.
#
# A generator whose body waits in a virtual thread keeps the running bit. The
# function that steps it waits with it and resumes it later (py_gen_step), and
# to everyone else it is executing, as it would be while an OS thread waits.
_GEN_UNWINDING: i64 = 4
_GEN_ENDS_QUIETLY: i64 = 8


def _gen_waits(gen) -> int:
    """1 when the resume of ``gen`` that just ended with None waits, 0 when it
    yielded. The body stores this with its state, so that the two differ."""
    return 1 if (load_i64(gen, 32) & 0x200000) != 0 else 0


def _gen_refuse_wait(gen) -> None:
    """End a generator that waits below a caller that cannot wait with it."""
    _gen_leave(gen)
    closed = py_gen_close(gen)
    if ptr_is_null(closed) == 0:
        py_decref(closed)
    py_clear_exception()
    # A cleanup that waits as well ends there: nobody can continue it.
    atomic_rmw_i64("or", gen, 40, 1, "release")
    py_raise_owned(py_exc_new(7, cstr("a generator has to wait, but its caller cannot be suspended; a virtual thread can wait in pcc.virtual_thread.call(next, iterator)")))


def _direct_request_for(gen):
    request = global_load_ptr("pcc_tls_gen_direct_request")
    if ptr_is_null(request) == 0 and ptr_eq(load_ptr(request, _DIRECT_TARGET), gen) != 0:
        return request
    return null()


@c_abi_export("py_gen_finish")
def py_gen_finish(gen, value):
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    before: i64 = i64(atomic_rmw_i64("or", gen, 40, 1, "release"))
    if (before & _GEN_UNWINDING) != 0:
        # Its owner is being cancelled: as with close(), a body that caught
        # GeneratorExit and returned does not stop the unwinding.
        py_raise_owned(py_exc_new(55, null()))
        return null()
    if (before & _GEN_ENDS_QUIETLY) != 0:
        return null()
    request = _direct_request_for(gen)
    if ptr_is_null(request) == 0:
        # The driving py_gen_next_direct takes the value from the finished
        # generator's send slot; no StopIteration is built for it.
        _set_send_value(gen, value)
        store_i64(request, _DIRECT_DELIVERED, 1)
        return null()
    if ptr_is_null(value) or ptr_eq(value, global_load_ptr("py_None")):
        stop = py_exc_new(8, null())
    else:
        stop = py_exc_new_with_value(8, value)       # PY_EXC_STOPITERATION
    if ptr_is_null(stop):
        return _require_result(
            null(),
            cstr("py_exc_new_with_value"),
            cstr("generator finish could not allocate StopIteration"),
        )
    py_raise(stop)
    py_decref(stop)
    return null()


@c_abi_export("py_gen_completed_resume")
def py_gen_completed_resume(gen, value):
    if not ptr_is_null(py_current_exception()):
        py_gen_set_done(gen)
        return null()
    return py_gen_finish(gen, value)


@c_abi_export("py_gen_completed")
def py_gen_completed(value):
    # The resume ABI accepts arbitrary managed userdata. A completed call
    # needs its result owner, not a list of suspended Python locals.
    if ptr_is_null(value):
        value = global_load_ptr("py_None")
    gen = py_gen_new(function_addr("py_gen_completed_resume"), value)
    if not ptr_is_null(gen):
        py_gen_set_may_park(gen)
    return gen


@c_abi_export("py_gen_take_completed")
def py_gen_take_completed(gen):
    # NULL means "use the normal generator protocol". Preserve any pending
    # exception; only a fresh completed continuation can bypass StopIteration.
    if not ptr_is_null(py_current_exception()):
        return null()
    gen = _checked_gen(gen)
    if ptr_is_null(gen) or load_i64(gen, 40) != 0:
        return null()
    resume = load_ptr(gen, 16)
    if ptr_eq(resume, function_addr("py_gen_completed_resume")) == 0:
        return null()
    # Claim the completion: a concurrent resume or take finds it taken.
    if atomic_cas_i64(gen, 40, 0, 1, "acq_rel", "relaxed") != 0:
        return null()
    # Borrowed from gen. The caller captures this owner before releasing gen.
    return pcc_gc_load_ptr(gen, ptr_add(gen, 24))


def _gen_sync_clear(slots, offset: int) -> None:
    pcc_gc_store_root(ptr_add(slots, offset), null())


def _gen_sync_build(slots) -> None:
    # gen0, result8, error16, yielded24, close-result32. All returned and
    # TLS-borrowed owners are captured before another runtime-port entry.
    if (load_i32(load_ptr(slots, 0), PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_SOURCE) != 0:
        # The call of a source generator, which another module compiled: its
        # value is the generator.
        py_incref(load_ptr(slots, 0))
        store_ptr(slots, 8, load_ptr(slots, 0))
        return
    completed = py_gen_take_completed(load_ptr(slots, 0))
    if ptr_is_null(completed) == 0:
        py_incref(completed)
        store_ptr(slots, 8, completed)
        return
    if ptr_is_null(py_current_exception()) == 0:
        return
    # A StopIteration that the body raises is the caller's, not a return.
    returned = stack_alloc(8)
    yielded = py_gen_next_direct(load_ptr(slots, 0), returned)
    if load_i64(returned, 0) != 0:
        store_ptr(slots, 8, yielded)
        return
    store_ptr(slots, 24, yielded)
    if ptr_is_null(yielded) == 0:
        # Preserve the existing explicit boundary for an unresolved dynamic
        # parking call inside a virtual thread; do not block its carrier.
        _gen_sync_clear(slots, 24)
        closed = py_gen_close(load_ptr(slots, 0))
        store_ptr(slots, 32, closed)
        _gen_sync_clear(slots, 32)
        py_clear_exception()
        py_raise_owned(py_exc_new(7, cstr("a call has to wait, but its caller cannot be suspended; a virtual thread can wait in pcc.virtual_thread.call(function, ...)")))
        return
    error = py_current_exception()
    if ptr_is_null(error):
        return
    py_incref(error)
    store_ptr(slots, 16, error)


@c_abi_export("py_gen_run_may_park_sync")
def py_gen_run_may_park_sync(gen):
    slots = stack_alloc(40)
    memset(slots, 0, 40)
    pcc_gc_frame_enter(global_addr("pcc_gen_sync_frame_map"), slots)
    pcc_gc_store_root(slots, gen)
    _gen_sync_build(slots)
    # On failure preserve the current exception across root cleanup.
    failed: int = 1 if ptr_is_null(load_ptr(slots, 8)) else 0
    if failed and ptr_is_null(load_ptr(slots, 16)):
        error = py_current_exception()
        if ptr_is_null(error) == 0:
            py_incref(error)
            store_ptr(slots, 16, error)
    _gen_sync_clear(slots, 32)
    _gen_sync_clear(slots, 24)
    _gen_sync_clear(slots, 0)
    # Restoring TLS comes after every other owner release: a generator's
    # finalizer must not replace the callback's original pending exception.
    if failed and ptr_is_null(load_ptr(slots, 16)) == 0:
        py_raise(load_ptr(slots, 16))
    _gen_sync_clear(slots, 16)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, 8))


def _gen_enter(gen) -> int:
    """Claim one resume of ``gen``: 1 when this caller now runs its frame.

    Word 40 of a generator holds bit 0 (done) and bit 1 (running). One CAS
    from 0 claims the frame, so a second resume, from inside the generator
    itself or from another thread, raises ValueError ("generator already
    executing", as CPython does) instead of entering the same frame twice.
    A finished generator raises StopIteration as before. An unwinding
    generator keeps that bit while it runs.
    """
    observed: i64 = i64(atomic_cas_i64(gen, 40, 0, 2, "acquire", "relaxed"))
    if observed == 0:
        return 1
    if observed == _GEN_UNWINDING:
        observed = i64(atomic_cas_i64(
            gen, 40, _GEN_UNWINDING, _GEN_UNWINDING | 2, "acquire", "relaxed"
        ))
        if observed == _GEN_UNWINDING:
            return 1
    if (observed & 2) != 0:
        running = py_exc_new(2, cstr("generator already executing"))
        py_raise_owned(running)
        return 0
    stop = py_exc_new(8, null())
    py_raise_owned(stop)
    return 0


def _gen_leave(gen) -> None:
    """Clear the running bit _gen_enter set, and that of a quiet end; the
    other bits stay."""
    atomic_rmw_i64("and", gen, 40, -11, "release")


@c_abi_export("py_gen_next")
def py_gen_next(gen):
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    if _gen_enter(gen) == 0:
        return null()
    result = _gen_resume(gen, null())
    if ptr_is_null(result) == 0 and _gen_waits(gen) != 0:
        _gen_refuse_wait(gen)
        return null()
    _gen_leave(gen)
    # Do not pass a fresh managed result through a runtime-port helper whose
    # entry can poll before the caller captures this ownership transfer.
    if ptr_is_null(result):
        request = _direct_request_for(gen)
        if ptr_is_null(request) != 0 or load_i64(request, _DIRECT_DELIVERED) == 0:
            py_runtime_error_if_unset(cstr("py_gen_next"), cstr("generator resume returned NULL without StopIteration or an exception"))
    return result


@c_abi_export("py_gen_iter_next")
def py_gen_iter_next(gen):
    """py_gen_next for a loop: the end of the body gives NULL without an
    exception, and its value is dropped. No StopIteration is made that the
    loop would only take away again."""
    if i64(atomic_cas_i64(gen, 40, 0, _GEN_ENDS_QUIETLY | 2, "acquire", "relaxed")) != 0:
        return py_gen_next(gen)
    result = _gen_resume(gen, null())
    if ptr_is_null(result) == 0 and _gen_waits(gen) != 0:
        _gen_refuse_wait(gen)
        return null()
    _gen_leave(gen)
    return result


@c_abi_export("py_gen_next_direct")
def py_gen_next_direct(gen, returned):
    """py_gen_next for a driver that consumes this generator's return.

    A return stores its value in the finished generator's send slot instead
    of raising StopIteration; ``returned`` then holds 1 and the result is a
    new reference to that value. Generators this one drives keep the ordinary
    protocol. It stays alive while it runs and the one collector never moves
    it, so py_gen_finish can recognize it by address.
    """
    store_i64(returned, 0, 0)
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    request = stack_alloc(_DIRECT_BYTES)
    store_ptr(request, _DIRECT_TARGET, gen)
    store_i64(request, _DIRECT_DELIVERED, 0)
    outer = global_load_ptr("pcc_tls_gen_direct_request")
    global_store_ptr("pcc_tls_gen_direct_request", request)
    result = py_gen_next(gen)
    global_store_ptr("pcc_tls_gen_direct_request", outer)
    if load_i64(request, _DIRECT_DELIVERED) != 0:
        result = pcc_gc_load_ptr(gen, ptr_add(gen, 48))
        py_incref(result)
        store_i64(returned, 0, 1)
    return result


def _gen_run(gen):
    """Enter the frame of ``gen``, which this caller has claimed."""
    resume = load_ptr(gen, 16)
    if ptr_is_null(resume):
        py_raise_owned(py_exc_new(8, null()))
        return null()
    frame = pcc_gc_load_ptr(gen, ptr_add(gen, 24))
    if (load_i32(gen, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
        frame = gen
    return call_ptr2(resume, gen, frame)


def _gen_resume(gen, value):
    """Resume ``gen``, which this caller has claimed, and send it ``value``.

    Bit 62 with a delegate cell denotes ``yield from`` outside a handler.
    With no cell it identifies an async yield and the body itself resumes.
    On delegation, a resumed body would only take its
    cells back, step the iterator and save the cells again. While the iterator
    yields it is stepped from here, under a frame record that shows the body
    where it is suspended; a body without a line stands for C code and has none.
    The iterator's end and its error are for the body: it continues at the state
    after its suspension, with the exception set.

    The iterator stays in its cell: only a running body changes the cells, and
    the running bit keeps everyone else from running it.
    """
    state: int = load_i64(gen, 32)
    if (state >> 62) != 1 or ((state >> 22) & 0xFFFFF) == 0:
        _set_send_value(gen, value)
        return _gen_run(gen)
    line: int = (state >> 42) & 0xFFFFF
    words = stack_alloc(32)
    record = null()
    if line != 0:
        record = words
        store_ptr(record, 24, gen)
    entered: int = py_recursion_enter(record, load_ptr(gen, PYGENOBJECT_CODE_OFFSET))
    if entered == 0:
        return null()
    if line != 0:
        store_i64(record, 0, line)
    cell: int = ((state >> 22) & 0xFFFFF) - 1
    iterator = load_ptr(gen, PYINLINEGENOBJECT_ITEMS_OFFSET + cell * C_POINTER_SIZE)
    if ptr_is_null(value) != 0 and is_tagged_int(iterator) == 0 and load_i32(iterator, 8) == PY_TYPE_GEN:
        result = py_gen_next(iterator)
    else:
        result = py_await_step(iterator, value, null())
    py_recursion_leave(record, entered)
    if ptr_is_null(result) != 0:
        store_i64(gen, 32, (state & 0x3FFFFFFFFFFFFFFF) + 1)
        return _gen_run(gen)
    return result


def _gen_send_claimed(gen, value):
    if load_i64(gen, 32) == 0 and not ptr_is_null(value):
        if ptr_eq(value, global_load_ptr("py_None")) == 0:
            py_raise_owned(py_exc_new(3, cstr("can't send non-None value to a just-started generator")))
            return null()
    return _gen_resume(gen, value)


def _gen_throw_claimed(gen, exc):
    if load_i64(gen, 32) == 0:
        # As in CPython, an exception thrown into a generator that never
        # started is raised before its first line: no handler in the body
        # sees it, and the generator is finished.
        atomic_rmw_i64("or", gen, 40, 1, "release")
        py_raise(exc)
        return null()
    _set_send_value(gen, global_load_ptr("py_None"))
    py_raise(exc)
    return _gen_run(gen)


@c_abi_export("py_gen_send")
def py_gen_send(gen, value):
    if not ptr_is_null(gen):
        if is_tagged_int(gen) == 0:
            if load_i32(gen, 8) == PY_TYPE_COROUTINE:       # PY_TYPE_COROUTINE
                return py_coroutine_send(gen, value, null())
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    if _gen_enter(gen) == 0:
        return null()
    result = _gen_send_claimed(gen, value)
    if ptr_is_null(result) == 0 and _gen_waits(gen) != 0:
        _gen_refuse_wait(gen)
        return null()
    _gen_leave(gen)
    # Do not pass a fresh managed result through a runtime-port helper whose
    # entry can poll before the caller captures this ownership transfer.
    if ptr_is_null(result):
        py_runtime_error_if_unset(cstr("py_gen_send"), cstr("generator send returned NULL without StopIteration or an exception"))
    return result


@c_abi_export("py_gen_throw")
def py_gen_throw(gen, exc):
    if not ptr_is_null(gen) and is_tagged_int(gen) == 0:
        if load_i32(gen, 8) == PY_TYPE_COROUTINE:
            return py_coroutine_send(gen, global_load_ptr("py_None"), exc)
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    if _gen_enter(gen) == 0:
        return null()
    result = _gen_throw_claimed(gen, exc)
    if ptr_is_null(result) == 0 and _gen_waits(gen) != 0:
        _gen_refuse_wait(gen)
        return null()
    _gen_leave(gen)
    # Do not pass a fresh managed result through a runtime-port helper whose
    # entry can poll before the caller captures this ownership transfer.
    if ptr_is_null(result):
        py_runtime_error_if_unset(cstr("py_gen_throw"), cstr("generator throw returned NULL without setting an exception"))
    return result


@c_abi_export("py_gen_step")
def py_gen_step(gen, value, exc, waits):
    """Resume ``gen`` for a function that can wait while ``gen`` waits.

    ``waits`` holds 1 after a step in which the body of ``gen`` waits, else 0.
    The caller then waits too and steps ``gen`` again with that 1, which
    continues the body where it waits. Any other step throws ``exc``, or sends
    ``value`` when ``exc`` is NULL.
    """
    waited: int = load_i64(waits, 0)
    store_i64(waits, 0, 0)
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    if waited != 0:
        result = _gen_run(gen)
    elif _gen_enter(gen) == 0:
        return null()
    elif ptr_is_null(exc) == 0:
        result = _gen_throw_claimed(gen, exc)
    else:
        result = _gen_send_claimed(gen, value)
    if ptr_is_null(result) == 0 and _gen_waits(gen) != 0:
        store_i64(waits, 0, 1)
        return result
    _gen_leave(gen)
    if ptr_is_null(result):
        py_runtime_error_if_unset(cstr("py_gen_step"), cstr("generator step returned NULL without setting an exception"))
        return null()
    if (i64(atomic_load_i64(gen, 40, "acquire")) & _GEN_UNWINDING) != 0:
        py_decref(result)
        py_raise_owned(py_exc_new(7, cstr("generator ignored GeneratorExit")))
        return null()
    return result


@c_abi_export("py_gen_close")
def py_gen_close(gen):
    gen = _checked_gen(gen)
    if ptr_is_null(gen):
        return null()
    # As _gen_enter, except that closing a finished generator returns None.
    observed: i64 = i64(atomic_cas_i64(gen, 40, 0, 2, "acquire", "relaxed"))
    if observed == _GEN_UNWINDING:
        # Closing a suspended cleanup ends it here; it may not suspend again.
        observed = i64(atomic_cas_i64(gen, 40, _GEN_UNWINDING, 2, "acquire", "relaxed"))
        if observed == _GEN_UNWINDING:
            observed = 0
    if (observed & 2) != 0:
        running = py_exc_new(2, cstr("generator already executing"))
        py_raise_owned(running)
        return null()
    if observed != 0:
        finished = global_load_ptr("py_None")
        py_incref(finished)
        return finished
    result = _gen_close_claimed(gen)
    _gen_leave(gen)
    return result


def _gen_close_claimed(gen):
    """py_gen_close once this caller holds the generator's running bit."""
    resume = load_ptr(gen, 16)
    if load_i64(gen, 32) == 0:
        # As in CPython, closing a generator that never started runs none
        # of its code: it is finished and close() returns None.
        atomic_rmw_i64("or", gen, 40, 1, "release")
        resume = null()
    if not ptr_is_null(resume):
        gen_slot = stack_alloc(8)
        exc_slot = stack_alloc(8)
        store_ptr(gen_slot, 0, null())
        store_ptr(exc_slot, 0, null())
        gen_root = pcc_gc_scheduler_root_register_handle(gen_slot)
        if ptr_is_null(gen_root):
            root_error = py_exc_new(19, null())
            py_raise(root_error)
            py_decref(root_error)
            return null()
        pcc_gc_store_root(gen_slot, gen)
        exc_root = pcc_gc_scheduler_root_register_handle(exc_slot)
        if ptr_is_null(exc_root):
            pcc_gc_store_root(gen_slot, null())
            pcc_gc_scheduler_root_unregister_handle(gen_root)
            root_error = py_exc_new(19, null())
            py_raise(root_error)
            py_decref(root_error)
            return null()
        exc = py_exc_new(55, null())      # PY_EXC_GENERATOREXIT
        if ptr_is_null(exc):
            pcc_gc_store_root(exc_slot, null())
            pcc_gc_scheduler_root_unregister_handle(exc_root)
            pcc_gc_store_root(gen_slot, null())
            pcc_gc_scheduler_root_unregister_handle(gen_root)
            return null()
        pcc_gc_store_root(exc_slot, exc)
        gen = load_ptr(gen_slot, 0)
        _set_send_value(gen, global_load_ptr("py_None"))
        py_raise(load_ptr(exc_slot, 0))
        py_decref(load_ptr(exc_slot, 0))  # TLS and root own the exception
        # Raising/decref may allocate or safepoint.  Reload the moving
        # generator from its updateable root before reading its frame.
        gen = load_ptr(gen_slot, 0)
        frame = pcc_gc_load_ptr(gen, ptr_add(gen, 24))
        if (load_i32(gen, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
            frame = gen
        resume = load_ptr(gen, 16)
        result = call_ptr2(resume, gen, frame)
        if not ptr_is_null(result):
            py_decref(result)
            pcc_gc_store_root(exc_slot, null())
            pcc_gc_scheduler_root_unregister_handle(exc_root)
            pcc_gc_store_root(gen_slot, null())
            pcc_gc_scheduler_root_unregister_handle(gen_root)
            if _gen_waits(gen) != 0:
                runtime_error = py_exc_new(7, cstr("a generator has to wait while it is closed, but its caller cannot be suspended"))
            else:
                runtime_error = py_exc_new(7, cstr("generator ignored GeneratorExit"))
            py_raise(runtime_error)
            py_decref(runtime_error)
            return null()
        if ptr_is_null(py_current_exception()):
            _require_result(
                null(),
                cstr("py_gen_close"),
                cstr(
                    "generator close resume returned NULL without setting an exception"
                ),
            )
        stop_cls = py_exc_builtin_class(8)
        stopped = py_exc_matches(py_current_exception(), stop_cls)
        exit_cls = py_exc_builtin_class(55)
        exiting = py_exc_matches(py_current_exception(), exit_cls)
        gen = load_ptr(gen_slot, 0)
        if stopped != 0:
            atomic_rmw_i64("or", gen, 40, 1, "release")
            # Python 3.13+: close() returns the generator's return value.
            # Reuse the registered injected-exception slot for that owner
            # before clearing the StopIteration that lends its field.
            value = py_stop_iteration_value(py_current_exception())
            if ptr_is_null(value):
                value = global_load_ptr("py_None")
            pcc_gc_store_root(exc_slot, value)
            py_clear_exception()
            pcc_gc_store_root(gen_slot, null())
            pcc_gc_scheduler_root_unregister_handle(gen_root)
            pcc_gc_scheduler_root_unregister_handle(exc_root)
            return pcc_gc_take_slot(exc_slot)
        elif exiting != 0:
            # Any GeneratorExit is a successful close, including one
            # explicitly raised by the body. Other BaseExceptions escape.
            atomic_rmw_i64("or", gen, 40, 1, "release")
            py_clear_exception()
        else:
            atomic_rmw_i64("or", gen, 40, 1, "release")
            pcc_gc_store_root(exc_slot, null())
            pcc_gc_scheduler_root_unregister_handle(exc_root)
            pcc_gc_store_root(gen_slot, null())
            pcc_gc_scheduler_root_unregister_handle(gen_root)
            return null()
        pcc_gc_store_root(exc_slot, null())
        pcc_gc_scheduler_root_unregister_handle(exc_root)
        pcc_gc_store_root(gen_slot, null())
        pcc_gc_scheduler_root_unregister_handle(gen_root)
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _gen_unwind_pending(gen):
    """Resume ``gen`` with the pending GeneratorExit and mark it unwinding.

    Returns the value its cleanup suspended with, or NULL with GeneratorExit
    or the cleanup's own error pending.
    """
    gen = _checked_gen(gen)
    if ptr_is_null(gen) or _gen_enter(gen) == 0:
        return null()
    atomic_rmw_i64("or", gen, 40, _GEN_UNWINDING, "release")
    resume = load_ptr(gen, 16)
    frame = pcc_gc_load_ptr(gen, ptr_add(gen, 24))
    if (load_i32(gen, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_INLINE_FRAME) != 0:
        frame = gen
    _set_send_value(gen, global_load_ptr("py_None"))
    result = call_ptr2(resume, gen, frame)
    if ptr_is_null(result) == 0 and _gen_waits(gen) != 0:
        return result
    _gen_leave(gen)
    if ptr_is_null(result):
        py_runtime_error_if_unset(cstr("py_gen_unwind"), cstr("generator unwind returned NULL without setting an exception"))
    elif (load_i32(gen, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GEN_SOURCE) != 0:
        py_decref(result)
        py_raise_owned(py_exc_new(7, cstr("generator ignored GeneratorExit")))
        return null()
    return result


@c_abi_export("py_gen_unwind")
def py_gen_unwind(gen):
    """Begin closing a suspended generator whose cleanup may suspend again.

    py_gen_close needs the cleanup to finish before it returns. Here a cleanup
    that suspends hands its value back like any other step, and later steps
    are ordinary resumes until the generator ends with GeneratorExit.
    """
    py_raise_owned(py_exc_new(55, null()))
    return _gen_unwind_pending(gen)


@c_abi_export("py_gen_unwind_child")
def py_gen_unwind_child(parent, child):
    """Unwind the child a suspended ``parent`` was driving when it was thrown into.

    An unwinding parent passes its pending GeneratorExit on, and drives the
    child further when this returns a value. Any other throw or a close()
    finishes the child before the parent continues; that returns NULL. A
    generator that waits gives up the claim that its suspended parent holds.
    """
    _gen_leave(child)
    word: i64 = i64(atomic_load_i64(parent, 40, "acquire"))
    if (word & _GEN_UNWINDING) == 0:
        py_gen_close_preserving_exception(child)
        return null()
    return _gen_unwind_pending(child)


@c_abi_export("py_gen_close_preserving_exception")
def py_gen_close_preserving_exception(gen) -> int:
    gen_slot = stack_alloc(8)
    store_ptr(gen_slot, 0, null())
    gen_root = pcc_gc_scheduler_root_register_handle(gen_slot)
    if ptr_is_null(gen_root):
        return -1
    pcc_gc_store_root(gen_slot, gen)
    borrowed = py_current_exception()
    saved_slot = stack_alloc(8)
    store_ptr(saved_slot, 0, null())
    saved_root = null()
    if ptr_is_null(borrowed) == 0:
        saved_root = pcc_gc_scheduler_root_register_handle(saved_slot)
        if ptr_is_null(saved_root):
            pcc_gc_store_root(gen_slot, null())
            pcc_gc_scheduler_root_unregister_handle(gen_root)
            return -1
        pcc_gc_store_root(saved_slot, borrowed)
        py_clear_exception()

    closed = py_gen_close(load_ptr(gen_slot, 0))
    if ptr_is_null(closed) == 0:
        py_decref(closed)
        saved = load_ptr(saved_slot, 0)
        if ptr_is_null(saved) == 0:
            py_raise(saved)
        if ptr_is_null(saved_root) == 0:
            pcc_gc_store_root(saved_slot, null())
            pcc_gc_scheduler_root_unregister_handle(saved_root)
        pcc_gc_store_root(gen_slot, null())
        pcc_gc_scheduler_root_unregister_handle(gen_root)
        return 0

    cleanup_error = py_current_exception()
    saved = load_ptr(saved_slot, 0)
    if (
        ptr_is_null(cleanup_error) == 0
        and ptr_is_null(saved) == 0
        and ptr_eq(cleanup_error, saved) == 0
    ):
        py_exc_set_context(cleanup_error, saved)
    if ptr_is_null(saved_root) == 0:
        pcc_gc_store_root(saved_slot, null())
        pcc_gc_scheduler_root_unregister_handle(saved_root)
    pcc_gc_store_root(gen_slot, null())
    pcc_gc_scheduler_root_unregister_handle(gen_root)
    return -1


@c_abi_export("py_gen_take_send")
def py_gen_take_send(gen):
    if ptr_is_null(gen) != 0 or is_tagged_int(gen) != 0 or load_i32(gen, 8) != PY_TYPE_GEN:
        return _refuse_non_gen()
    none = global_load_ptr("py_None")
    value = pcc_gc_load_ptr(gen, ptr_add(gen, 48))
    if ptr_eq(value, none) != 0:
        # Nothing was sent. None is immortal: no reference changes hands.
        return none
    if ptr_is_null(value):
        value = none
    py_incref(value)
    pcc_gc_store_ptr(gen, ptr_add(gen, 48), none)
    return value
