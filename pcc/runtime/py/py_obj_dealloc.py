"""pcc-Python runtime ported from the removed C file py_obj_dealloc.c.

Type-specific object deallocators. The refcount dispatch in py_obj.py
still calls these symbols by name; the pcc-Python runtime archive
replaces the C object with this module while preserving the ABI.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import (
    PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET, PYCPYHANDLEOBJECT_SIZE,
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_GC_TRACKED,
    PY_FLAG_STR_INTERNED,
    PY_FLAG_STR_OFFSETS,
    PY_FLAG_WEAK_REFERENCED,
    PY_TYPE_BYTEARRAY, PYBYTEARRAYOBJECT_BLOCK_OFFSET,
)
from pcc.runtime.py.py_abi_constants import DICTENTRY_KEY_OFFSET, DICTENTRY_SIZE, DICTENTRY_VALUE_OFFSET, PYDICTOBJECT_CAPACITY_OFFSET, PYDICTOBJECT_ENTRIES_OFFSET, PYDICTOBJECT_ENTRIES_USED_OFFSET, PYDICTOBJECT_INDICES_OFFSET, PYLISTOBJECT_CAPACITY_OFFSET, PYLISTOBJECT_ITEMS_OFFSET, PYLISTOBJECT_LENGTH_OFFSET, PYLISTOBJECT_SIZE, PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_REFCOUNT_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET, PYSTROBJECT_CP_LEN_OFFSET, PYTUPLEOBJECT_ITEMS_OFFSET, PYTUPLEOBJECT_LEN_OFFSET, PY_FLAG_IMMORTAL, PY_TYPE_BYTES, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_COMPLEX, PY_TYPE_CONTINUATION, PY_TYPE_COROUTINE, PY_TYPE_CPY_HANDLE, PY_TYPE_CLASS, PY_TYPE_CLASSMETHOD, PY_TYPE_DICT, PY_TYPE_DESCRIBED_LAYOUT, PY_TYPE_EXC, PY_TYPE_FILE, PY_TYPE_FLOAT, PY_TYPE_FUNC, PY_TYPE_GEN, PY_TYPE_INSTANCE, PY_TYPE_INT, PY_TYPE_ITER, PY_TYPE_LIST, PY_TYPE_MEMORYVIEW, PY_TYPE_MANAGED_BUFFER, PY_TYPE_PROPERTY, PY_TYPE_SET, PY_TYPE_STR, PY_TYPE_STATICMETHOD, PY_TYPE_TASK, PY_TYPE_THREAD, PY_TYPE_THREAD_CONDITION, PY_TYPE_THREAD_EVENT, PY_TYPE_THREAD_LOCK, PY_TYPE_THREAD_RLOCK, PY_TYPE_THREAD_SEMAPHORE, PY_TYPE_TUPLE, PY_TYPE_USER_CLASS_START, PY_TYPE_VALUEBOX, PY_TYPE_VIRTUAL_THREAD, PY_TYPE_VTHREAD_CHANNEL, PY_TYPE_WEAKREF
from pcc.unsafe import (
    atomic_load_i64,
    atomic_rmw_i64,
    call_void_ptr1,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    define_thread_local_i32,
    define_thread_local_ptr_null,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i32,
    store_i64,
    store_ptr,
)


py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_forget_interned = extern("py_str_forget_interned", (c_ptr,), c_void)
pcc_gc_release_nonterminal_tail = extern("pcc_gc_release_nonterminal_tail", (c_ptr, c_int64), c_int64)
pcc_rt_deferred_gone = extern("pcc_rt_deferred_gone", (c_ptr,), c_void)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_gc_free_terminal_leaf = extern("pcc_gc_free_terminal_leaf", (c_ptr,), c_int64)
pcc_gc_granule_is_object_start = extern("pcc_gc_granule_is_object_start", (c_ptr,), c_int64)
pcc_gc_frees_unnoted = extern("pcc_gc_frees_unnoted", (), c_int64)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_visit_object_slots = extern("pcc_gc_visit_object_slots", (c_ptr,c_ptr,c_ptr),c_int64)
py_dealloc_func = extern("py_dealloc_func", (c_ptr,), c_void)
py_dealloc_iter = extern("py_dealloc_iter", (c_ptr,), c_void)
py_dealloc_gen = extern("py_dealloc_gen", (c_ptr,), c_void)
py_dealloc_coroutine = extern("py_dealloc_coroutine", (c_ptr,), c_void)
py_dealloc_continuation = extern("py_dealloc_continuation", (c_ptr,), c_void)
py_dealloc_task = extern("py_dealloc_task", (c_ptr,), c_void)
py_dealloc_memoryview = extern("py_dealloc_memoryview", (c_ptr,), c_void)
py_dealloc_managed_buffer = extern("py_dealloc_managed_buffer", (c_ptr,), c_void)
py_dealloc_weakref = extern("py_dealloc_weakref", (c_ptr,), c_void)
py_file_finalize = extern("py_file_finalize", (c_ptr,), c_void)
py_file_finalize_pending = extern("py_file_finalize_pending", (c_ptr,), c_int64)
pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)
pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)
py_dealloc_thread_lock = extern("py_dealloc_thread_lock", (c_ptr,), c_void)
py_dealloc_thread_rlock = extern("py_dealloc_thread_rlock", (c_ptr,), c_void)
py_dealloc_thread_event = extern("py_dealloc_thread_event", (c_ptr,), c_void)
py_dealloc_thread_condition = extern(
    "py_dealloc_thread_condition", (c_ptr,), c_void,
)
py_dealloc_thread_semaphore = extern(
    "py_dealloc_thread_semaphore", (c_ptr,), c_void,
)
py_dealloc_thread_thread = extern("py_dealloc_thread_thread", (c_ptr,), c_void)
py_dealloc_virtual_thread = extern("py_dealloc_virtual_thread", (c_ptr,), c_void)
py_dealloc_vthread_channel = extern(
    "py_dealloc_vthread_channel", (c_ptr,), c_void
)
py_class_dealloc = extern("py_class_dealloc", (c_ptr,), c_void)
py_instance_dealloc = extern("py_instance_dealloc", (c_ptr,), c_void)
py_descriptor_dealloc = extern("py_descriptor_dealloc", (c_ptr,), c_void)
py_dealloc_exc = extern("py_dealloc_exc", (c_ptr,), c_void)
pcc_capi_dealloc_cext_object = extern(
    "pcc_capi_dealloc_cext_object",
    (c_ptr, c_int64),
    c_int64,
)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_debug_bad_dict_slot = extern(
    "pcc_debug_bad_dict_slot", (c_ptr, c_int64, c_int64, c_ptr, c_int64), c_void,
)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_runtime_tripwire_fail = extern(
    "pcc_runtime_tripwire_fail",
    (c_ptr, c_ptr, c_int32),
    c_void,
)
pcc_gc_tripwire_defer_or_fail = extern(
    "pcc_gc_tripwire_defer_or_fail",
    (c_ptr, c_ptr, c_int32),
    c_int32,
)

# Dealloc cascades are per thread, as CPython's trashcan: each thread counts
# its own nesting and queues its own deep deaths, and only it drains them.
# One process-wide nesting depth and queue let a thread drain another's
# queue, lose depth updates and judge a cascade over while another thread
# was still inside one. The process count below is the queued deaths of all
# threads, for the compiler's memory profile.
define_thread_local_i32("pcc_dealloc_depth", 0)
define_thread_local_ptr_null("pcc_dealloc_trash_head")
define_thread_local_ptr_null("pcc_dealloc_trash_tail")
define_global_i64("pcc_dealloc_trash_pending_count", 0)
define_global_ptr_null("py_cpy_handle_release_fn")


def _dealloc_should_defer(tag: int) -> bool:
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return False
    if tag == PY_TYPE_LIST:
        return True
    if tag == PY_TYPE_TUPLE or tag == PY_TYPE_DESCRIBED_LAYOUT:
        return True
    if tag == PY_TYPE_DICT:
        return True
    if tag == PY_TYPE_SET:
        return True
    if tag == PY_TYPE_INSTANCE or tag == PY_TYPE_VALUEBOX:
        return True
    if tag == PY_TYPE_EXC:
        return True
    if tag == PY_TYPE_ITER:
        return True
    if tag == PY_TYPE_GEN:
        return True
    if tag == PY_TYPE_COROUTINE:
        return True
    if tag == PY_TYPE_CONTINUATION:
        return True
    if tag == PY_TYPE_TASK:
        return True
    if tag == PY_TYPE_VIRTUAL_THREAD:
        return True
    if tag == PY_TYPE_VTHREAD_CHANNEL:
        return True
    if tag == PY_TYPE_PROPERTY:
        return True
    if tag == PY_TYPE_CLASSMETHOD:
        return True
    if tag == PY_TYPE_STATICMETHOD:
        return True
    if tag >= PY_TYPE_USER_CLASS_START:
        return True
    return False


def _debug_check_dict_dealloc_slot(
    dict_obj,
    index: int,
    offset: int,
    obj,
) -> None:
    if ptr_is_null(obj) != 0:
        return
    if is_tagged_int(obj) != 0:
        return
    flags: int = load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return
    if load_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET) <= 0:
        pcc_debug_bad_dict_slot(dict_obj, index, offset, obj, load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET))


@c_abi_export("pcc_gc_dealloc_typed")
def _dealloc_dispatch(o, tag: int) -> None:
    # A user class's instances first: thirty comparisons were a sixth of
    # freeing one. Extension types keep their own release below.
    if tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE:
        py_instance_dealloc(o)
        return
    if tag == PY_TYPE_INT:
        py_dealloc_int(o)
        return
    if tag == PY_TYPE_FLOAT:
        py_dealloc_float(o)
        return
    if tag == PY_TYPE_STR:
        py_dealloc_str(o)
        return
    if tag == PY_TYPE_BYTEARRAY:
        py_dealloc_bytearray(o)
        return
    if tag == PY_TYPE_LIST:
        py_dealloc_list(o)
        return
    if tag == PY_TYPE_TUPLE:
        py_dealloc_tuple(o)
        return
    if tag == PY_TYPE_DESCRIBED_LAYOUT:
        py_dealloc_described_layout(o)
        return
    if tag == PY_TYPE_DICT:
        py_dealloc_dict(o)
        return
    if tag == PY_TYPE_EXC:
        py_dealloc_exc(o)
        return
    if tag == PY_TYPE_SET:
        py_dealloc_set(o)
        return
    if tag == PY_TYPE_FUNC:
        py_dealloc_func(o)
        return
    if tag == PY_TYPE_ITER:
        py_dealloc_iter(o)
        return
    if tag == PY_TYPE_GEN:
        py_dealloc_gen(o)
        return
    if tag == PY_TYPE_COROUTINE:
        py_dealloc_coroutine(o)
        return
    if tag == PY_TYPE_CONTINUATION:
        py_dealloc_continuation(o)
        return
    if tag == PY_TYPE_TASK:
        py_dealloc_task(o)
        return
    if tag == PY_TYPE_VIRTUAL_THREAD:
        py_dealloc_virtual_thread(o)
        return
    if tag == PY_TYPE_VTHREAD_CHANNEL:
        py_dealloc_vthread_channel(o)
        return
    if tag == PY_TYPE_MEMORYVIEW:
        py_dealloc_memoryview(o)
        return
    if tag == PY_TYPE_MANAGED_BUFFER:
        py_dealloc_managed_buffer(o)
        return
    if tag == PY_TYPE_WEAKREF:
        py_dealloc_weakref(o)
        return
    if tag == PY_TYPE_FILE:
        py_dealloc_file(o)
        return
    if tag == PY_TYPE_THREAD_LOCK:
        py_dealloc_thread_lock(o)
        return
    if tag == PY_TYPE_THREAD_RLOCK:
        py_dealloc_thread_rlock(o)
        return
    if tag == PY_TYPE_THREAD_EVENT:
        py_dealloc_thread_event(o)
        return
    if tag == PY_TYPE_THREAD_CONDITION:
        py_dealloc_thread_condition(o)
        return
    if tag == PY_TYPE_THREAD_SEMAPHORE:
        py_dealloc_thread_semaphore(o)
        return
    if tag == PY_TYPE_THREAD:
        py_dealloc_thread_thread(o)
        return
    if tag == PY_TYPE_CLASS:
        py_class_dealloc(o)
        return
    if tag == PY_TYPE_INSTANCE or tag == PY_TYPE_VALUEBOX:
        py_instance_dealloc(o)
        return
    if tag == PY_TYPE_CPY_HANDLE:
        py_dealloc_cpy_handle(o)
        return
    if (
        tag == PY_TYPE_PROPERTY
        or tag == PY_TYPE_CLASSMETHOD
        or tag == PY_TYPE_STATICMETHOD
    ):
        py_descriptor_dealloc(o)
        return
    if pcc_capi_dealloc_cext_object(o, tag) != 0:
        return
    if tag >= PY_TYPE_USER_CLASS_START:
        py_instance_dealloc(o)
        return
    py_dealloc_generic(o)


def _cpy_handle_tripwire(message, line: int) -> None:
    pcc_runtime_tripwire_fail(
        message,
        cstr("pcc/runtime/py/py_obj_dealloc.py"),
        line,
    )


def _cpy_handle_owner_tripwire(message, line: int) -> None:
    # PCC_GC_OWNER_TRIPWIRE: the move runs inside GC3 oldification while the
    # caller owns the graph lock, where the fatal log sink must not run.  A
    # lock owner records the violation for the outer unlock to report; an
    # unlocked caller still aborts here.  Either way the caller bails before
    # the move, which would otherwise drop an owned foreign reference.
    pcc_gc_tripwire_defer_or_fail(
        message,
        cstr("pcc/runtime/py/py_obj_dealloc.py"),
        line,
    )


@c_abi_export("py_cpy_handle_set_release_fn")
def py_cpy_handle_set_release_fn(fn) -> None:
    global_store_ptr("py_cpy_handle_release_fn", fn)


@c_abi_export("py_cpy_handle_new")
def py_cpy_handle_new(cpy_ref):
    if ptr_is_null(cpy_ref):
        _cpy_handle_tripwire(
            cstr("py_cpy_handle_new: cannot own a NULL foreign reference"),
            229,
        )
        return null()
    # The allocator zeroes c_owners; GC0 uses only the ordinary header count.
    box = pcc_gc_alloc(PYCPYHANDLEOBJECT_SIZE, PY_TYPE_CPY_HANDLE, 0)
    if ptr_is_null(box):
        return null()
    store_ptr(box, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET, cpy_ref)
    return box


@c_abi_export("py_cpy_handle_get")
def py_cpy_handle_get(o):
    if ptr_is_null(o) or is_tagged_int(o):
        return null()
    if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CPY_HANDLE:
        return null()
    return load_ptr(o, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET)


@c_abi_export("pcc_cpy_handle_move_owned_ref")
def pcc_cpy_handle_move_owned_ref(from_obj, to_obj) -> None:
    valid: bool = False
    if (
        not ptr_is_null(from_obj)
        and not ptr_is_null(to_obj)
        and not ptr_eq(from_obj, to_obj)
        and not is_tagged_int(from_obj)
        and not is_tagged_int(to_obj)
    ):
        valid = (
            load_i32(from_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            == PY_TYPE_CPY_HANDLE
            and load_i32(to_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            == PY_TYPE_CPY_HANDLE
        )
    if not valid:
        _cpy_handle_owner_tripwire(
            cstr("pcc_cpy_handle_move_owned_ref: invalid native-handle move"),
            258,
        )
        return
    owned = load_ptr(from_obj, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET)
    if ptr_is_null(owned):
        _cpy_handle_owner_tripwire(
            cstr(
                "pcc_cpy_handle_move_owned_ref: source has no owned foreign reference"
            ),
            268,
        )
        return
    destination = load_ptr(to_obj, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET)
    if not ptr_is_null(destination) and not ptr_eq(destination, owned):
        _cpy_handle_owner_tripwire(
            cstr(
                "pcc_cpy_handle_move_owned_ref: destination owns a different foreign reference"
            ),
            277,
        )
        return
    store_ptr(from_obj, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET, null())
    store_ptr(to_obj, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET, owned)


@c_abi_export("py_dealloc_cpy_handle")
def py_dealloc_cpy_handle(o) -> None:
    valid: bool = False
    if not ptr_is_null(o) and not is_tagged_int(o):
        valid = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CPY_HANDLE
    if not valid:
        _cpy_handle_tripwire(
            cstr("py_dealloc_cpy_handle: invalid native-handle object"),
            258,
        )
        return

    foreign = load_ptr(o, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET)
    release = global_load_ptr("py_cpy_handle_release_fn")
    if not ptr_is_null(foreign) and ptr_is_null(release):
        _cpy_handle_tripwire(
            cstr("py_dealloc_cpy_handle: owned foreign reference has no release hook"),
            268,
        )
        return
    if not ptr_is_null(foreign):
        call_void_ptr1(release, foreign)
    store_ptr(o, PYCPYHANDLEOBJECT_FOREIGN_REF_OFFSET, null())
    pcc_gc_free_object_memory(o)


def _trash_enqueue(o, tag: int) -> bool:
    node = malloc(24)
    if ptr_is_null(node) != 0:
        return False
    store_ptr(node, 0, o)
    store_i64(node, 8, tag)
    store_ptr(node, 16, null())
    tail = global_load_ptr("pcc_dealloc_trash_tail")
    if ptr_is_null(tail) == 0:
        store_ptr(tail, 16, node)
    else:
        global_store_ptr("pcc_dealloc_trash_head", node)
    global_store_ptr("pcc_dealloc_trash_tail", node)
    atomic_rmw_i64("add", global_addr("pcc_dealloc_trash_pending_count"), 0, 1, "acq_rel")
    return True


@c_abi_export("pcc_dealloc_defer_cext")
def pcc_dealloc_defer_cext(o) -> int:
    # C extensions choose the point after untracking where it is safe to
    # resume tp_dealloc later. A failed enqueue must run the body inline.
    if load_i32(global_addr("pcc_dealloc_depth"), 0) <= 48:
        return 0
    return 1 if _trash_enqueue(o, load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)) else 0


def _trash_drain() -> None:
    while True:
        node = global_load_ptr("pcc_dealloc_trash_head")
        if ptr_is_null(node) != 0:
            return
        nxt = load_ptr(node, 16)
        global_store_ptr("pcc_dealloc_trash_head", nxt)
        if ptr_is_null(nxt) != 0:
            global_store_ptr("pcc_dealloc_trash_tail", null())
        obj = load_ptr(node, 0)
        tag: int = load_i64(node, 8)
        free(node)
        _dealloc_dispatch(obj, tag)
        # Pending until its fields are torn down: see pcc_dealloc_trash_pending.
        atomic_rmw_i64("sub", global_addr("pcc_dealloc_trash_pending_count"), 0, 1, "acq_rel")


@c_abi_export("pcc_dealloc_trash_pending")
def pcc_dealloc_trash_pending() -> int:
    """Deaths queued by any thread whose fields are not torn down yet."""
    return atomic_load_i64(global_addr("pcc_dealloc_trash_pending_count"), 0, "acquire")


@c_abi_export("pcc_dealloc_with_trash")
def pcc_dealloc_with_trash(o, tag: int) -> None:
    depth_slot = global_addr("pcc_dealloc_depth")
    depth: int = load_i32(depth_slot, 0)
    # Shallow-recursion allowance, every backend (CPython trashcan precedent,
    # level 50): cascades up to this depth dealloc inline, depth-first, which
    # is also CPython's __del__ order; only deeper chains go through the
    # queue, which keeps the C stack bounded.  Queueing every nested death
    # paid a 24-byte node malloc/free per contained object.
    defer_depth: int = 48
    if depth > defer_depth:
        if _dealloc_should_defer(tag):
            if _trash_enqueue(o, tag):
                return
    store_i32(depth_slot, 0, depth + 1)
    _dealloc_dispatch(o, tag)
    depth_after: int = load_i32(depth_slot, 0)
    if depth_after == 1:
        _trash_drain()
    store_i32(depth_slot, 0, depth_after - 1)


@c_abi_export("pcc_dealloc_alone")
def pcc_dealloc_alone(o, tag: int) -> int:
    """The end of a dead object for the only thread, as _py_decref_finish_values
    has it for the types below, without the questions whose answers are known:
    1, or 0 with nothing done. pcc/proof/lone_death.py proves that the same
    happens in the same order.
    """
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_WEAK_REFERENCED) != 0:
        return 0
    if (tag == PY_TYPE_STR or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
            or tag == PY_TYPE_BYTES or tag == PY_TYPE_COMPLEX):
        if (flags & (PY_FLAG_GC_TRACKED | PY_FLAG_STR_INTERNED | PY_FLAG_STR_OFFSETS)) != 0:
            return 0
        return 1 if pcc_gc_free_terminal_leaf(o) != 0 else 0
    if tag != PY_TYPE_TUPLE and tag != PY_TYPE_LIST and tag != PY_TYPE_EXC and tag != PY_TYPE_DICT:
        return 0
    depth_slot = global_addr("pcc_dealloc_depth")
    depth: int = load_i32(depth_slot, 0)
    if depth > 48 or pcc_gc_frees_unnoted() == 0 or pcc_gc_granule_is_object_start(o) != 1:
        return 0
    if (flags & PY_FLAG_GC_TRACKED) != 0:
        py_gc_untrack(o)
    store_i32(depth_slot, 0, depth + 1)
    if tag == PY_TYPE_TUPLE:
        py_dealloc_tuple(o)
    elif tag == PY_TYPE_LIST:
        py_dealloc_list(o)
    elif tag == PY_TYPE_EXC:
        py_dealloc_exc(o)
    else:
        py_dealloc_dict(o)
    depth_after: int = load_i32(depth_slot, 0)
    if depth_after == 1:
        _trash_drain()
    store_i32(depth_slot, 0, depth_after - 1)
    return 1


@c_abi_export("py_dealloc_int")
def py_dealloc_int(o) -> None:
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_float")
def py_dealloc_float(o) -> None:
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_str")
def py_dealloc_str(o) -> None:
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_STR_INTERNED) != 0:
        py_str_forget_interned(o)
    if (flags & PY_FLAG_STR_OFFSETS) != 0:
        state: int = load_i64(o, PYSTROBJECT_CP_LEN_OFFSET)
        if state < -1:
            free(int_to_ptr(0 - state))
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_bytearray")
def py_dealloc_bytearray(o) -> None:
    # Growth retires raw blocks with their bytearray so a borrowed payload
    # remains addressable across allocation. Each block links to its predecessor.
    block = load_ptr(o, PYBYTEARRAYOBJECT_BLOCK_OFFSET)
    while ptr_is_null(block) == 0:
        previous = load_ptr(block, 0)
        free(block)
        block = previous
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_list")
def py_dealloc_list(o) -> None:
    length: int = load_i64(o, PYLISTOBJECT_LENGTH_OFFSET)
    items = load_ptr(o, PYLISTOBJECT_ITEMS_OFFSET)
    # Match list stack-unwind order: release the last element first.
    # Reload each child after earlier finalizers may have collected/moved it.
    i: int = length
    while ptr_is_null(items) == 0 and i > 0:
        remaining: int = pcc_gc_release_nonterminal_tail(items, i)
        if remaining < i:
            i = remaining
            continue
        i = i - 1
        item = pcc_gc_load_ptr(o, ptr_add(items, i * 8))
        if ptr_is_null(item) == 0:
            py_decref(item)
    store_i64(o, PYLISTOBJECT_LENGTH_OFFSET, 0)
    store_i64(o, PYLISTOBJECT_CAPACITY_OFFSET, 0)
    store_ptr(o, PYLISTOBJECT_ITEMS_OFFSET, null())
    # A small nonmoving list's inline payload is retired with its owner.
    if ptr_eq(items, ptr_add(o, PYLISTOBJECT_SIZE)) == 0:
        free(items)
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_tuple")
def py_dealloc_tuple(o) -> None:
    length: int = load_i64(o, PYTUPLEOBJECT_LEN_OFFSET)
    # A tuple retires its element owners in reverse order, like CPython.
    i: int = length
    while i > 0:
        remaining: int = pcc_gc_release_nonterminal_tail(ptr_add(o, PYTUPLEOBJECT_ITEMS_OFFSET), i)
        if remaining < i:
            i = remaining
            continue
        i = i - 1
        item = pcc_gc_load_ptr(o, ptr_add(o, PYTUPLEOBJECT_ITEMS_OFFSET + i * 8))
        if ptr_is_null(item) == 0:
            py_decref(item)
    pcc_gc_free_object_memory(o)


def _described_release_slot(slot, role: int, owner) -> None:
    if role != 1:
        return
    child = pcc_gc_load_ptr(owner, slot)
    store_ptr(slot,0,null())
    if ptr_is_null(child) == 0:
        py_decref(child)


@c_abi_export("py_dealloc_described_layout")
def py_dealloc_described_layout(o) -> None:
    # At terminal count the owner is already untracked and owns its bytes
    # until this function frees them. Sweep has cleared candidate edges;
    # ordinary terminal release clears each remaining owned reference once.
    pcc_gc_visit_object_slots(o,_described_release_slot,o)
    pcc_rt_deferred_gone(o)
    pcc_gc_free_object_memory(o)


# The capacity of a dict without tables of its own (pcc_dict_no_tables of
# py_dict.py).
_DICT_NO_TABLES = 1


@c_abi_export("py_dealloc_dict")
def py_dealloc_dict(o) -> None:
    if load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:
        pcc_gc_free_object_memory(o)
        return
    entries = load_ptr(o, PYDICTOBJECT_ENTRIES_OFFSET)
    if ptr_is_null(entries) == 0:
        entries_used: int = load_i64(o, PYDICTOBJECT_ENTRIES_USED_OFFSET)
        i: int = 0
        while i < entries_used:
            off: int = i * DICTENTRY_SIZE
            key = load_ptr(entries, off + DICTENTRY_KEY_OFFSET)
            if ptr_is_null(key) == 0:
                key = pcc_gc_load_ptr(o, ptr_add(entries, off + DICTENTRY_KEY_OFFSET))
                value = pcc_gc_load_ptr(o, ptr_add(entries, off + DICTENTRY_VALUE_OFFSET))
                _debug_check_dict_dealloc_slot(o, i, 8, key)
                _debug_check_dict_dealloc_slot(o, i, 16, value)
                py_decref(key)
                if ptr_is_null(value) == 0:
                    py_decref(value)
            i = i + 1
    # The entries are in the same piece of memory.
    free(load_ptr(o, PYDICTOBJECT_INDICES_OFFSET))
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_set")
def py_dealloc_set(o) -> None:
    entries = load_ptr(o, 40)
    if ptr_is_null(entries) == 0:
        dummy = global_load_ptr("py_set_dummy")
        capacity: int = load_i64(o, 24)
        i: int = 0
        while i < capacity:
            key = load_ptr(entries, i * 16 + 8)
            if ptr_is_null(key) == 0:
                if ptr_eq(key, dummy) == 0:
                    key = pcc_gc_load_ptr(o, ptr_add(entries, i * 16 + 8))
                    py_decref(key)
            i = i + 1
        free(entries)
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_file")
def py_dealloc_file(o) -> None:
    # The collector finalizes a file before it takes the layers out of it.
    if py_file_finalize_pending(o) != 0:
        # An error of the close names the file, so it counts once meanwhile.
        store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET,
                  load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & ~PY_FLAG_GC_DEALLOCATING)
        pcc_refcount_incref(o)
        py_file_finalize(o)
        if pcc_refcount_decref(o) != 0:
            pcc_runtime_tripwire_fail(cstr("py_dealloc_file: closing a dead file gave it an owner"),
                                      cstr("pcc/runtime/py/py_obj_dealloc.py"), 699)
        store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET,
                  load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) | PY_FLAG_GC_DEALLOCATING)
    free(load_ptr(o, 48))  # what the file was opened with (py_file._FILE_OPENED)
    # The file below it, a text file's buffer or a buffered file's raw one.
    py_decref(pcc_gc_load_ptr(o, ptr_add(o, 56)))
    # The attributes a program gave it (py_file._FILE_DICT).
    py_decref(pcc_gc_load_ptr(o, ptr_add(o, 64)))
    # Deferred linked text close custody, if present.
    py_decref(pcc_gc_load_ptr(o, ptr_add(o, 72)))
    pcc_gc_free_object_memory(o)


@c_abi_export("py_dealloc_generic")
def py_dealloc_generic(o) -> None:
    pcc_gc_free_object_memory(o)
