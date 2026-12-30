"""pcc-Python runtime ported from the removed C file py_tuple.c.

Each public entry point is decorated with ``@c_abi_export(<name>)`` so
pcc emits the unmangled C-ABI symbol name directly. This lets the
.o produced from this module drop-in replace py_tuple.o at link time.

Layout:

    typedef struct {
        PyObjectHeader h;          // 16 bytes (i64 refcount, i32 tag, i32 flags)
        int64_t        len;        // 8 bytes
        PyObject      *items[];    // flexible array of owned refs
    } PyTupleObject;

Offsets: 0 refcount, 8 type_tag, 12 flags, 16 len, 24 items[0...]

Layout constants are imported from the generated ABI module.  Closed-world
native constant exports keep these as compile-time values in library objects;
there is no module-init dependency.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    PYTUPLEOBJECT_SIZE,
    PY_FLAG_GC_TRACKED,
    PY_FLAG_IMMORTAL,
    PY_TYPE_CLASS,
    PY_TYPE_COROUTINE,
    PY_TYPE_CONTINUATION,
    PY_TYPE_DESCRIBED_LAYOUT,
    PY_TYPE_FILE,
    PY_TYPE_DICT,
    PY_TYPE_EXC,
    PY_TYPE_FUNC,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_ITER,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_TASK,
    PY_TYPE_THREAD,
    PY_TYPE_VIRTUAL_THREAD,
    PY_TYPE_VTHREAD_CHANNEL,
    PY_TYPE_USER,
    PY_TYPE_WEAKREF,
)
from pcc.unsafe import (
    cstr,
    define_global_i32,
    define_global_i64_array,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    store_i64,
    store_ptr,
    stack_alloc,
)


py_incref         = extern("py_incref",        (c_ptr,),                             c_void)
pcc_gc_share_run  = extern("pcc_gc_share_run", (c_ptr, c_int64, c_int64, c_ptr),     c_void)
py_decref         = extern("py_decref",        (c_ptr,),                             c_void)
py_list_len       = extern("py_list_len",      (c_ptr,),                             c_int64)
py_list_get       = extern("py_list_get",      (c_ptr, c_int64),                     c_ptr)
pcc_list_lock     = extern("pcc_list_lock",    (c_ptr,),                             c_void)
pcc_list_unlock   = extern("pcc_list_unlock",  (c_ptr,),                             c_void)
py_obj_len        = extern("py_obj_len",       (c_ptr,),                             c_int64)
py_obj_getitem_i64 = extern("py_obj_getitem_i64", (c_ptr, c_int64),                  c_ptr)
py_obj_eq         = extern("py_obj_eq",        (c_ptr, c_ptr),                       c_int64)
py_int_value_i64  = extern("py_int_value_i64", (c_ptr,),                             c_int64)
py_search_bound_i64 = extern("py_search_bound_i64", (c_ptr,), c_int64)
py_err_occurred   = extern("py_err_occurred",  (),                                   c_int64)
py_gc_track       = extern("py_gc_track",       (c_ptr,),                             c_void)
py_exc_new        = extern("py_exc_new",        (c_int64, c_ptr),                     c_ptr)
py_raise          = extern("py_raise",          (c_ptr,),                             c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_gc_store_ptr  = extern("pcc_gc_store_ptr",  (c_ptr, c_ptr, c_ptr),                c_void)
pcc_gc_load_ptr   = extern("pcc_gc_load_ptr",   (c_ptr, c_ptr),                       c_ptr)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
pcc_gc_alloc      = extern("pcc_gc_alloc",      (c_int64, c_int32, c_int32),          c_ptr)
_pcc_debug_bad_incref = extern("pcc_debug_bad_incref", (c_ptr, c_int32), c_void)
getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)


py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_extend_items = extern("py_list_extend_items", (c_ptr, c_ptr), c_void)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_store_root_take = extern("pcc_gc_store_root_take", (c_ptr, c_ptr), c_void)



pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_void)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_entry_key_at = extern("py_dict_entry_key_at", (c_ptr, c_int64), c_ptr)


_TUPLE_MOST_ITEMS = 134217728


def _debug_bad_container(o, code: int) -> None:
    if ptr_is_null(getenv(cstr("PCC_DEBUG_RUNTIME"))) == 0:
        _pcc_debug_bad_incref(o, code)


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(o) -> bool:
    """Whether the Python value ``o`` has a readable header.

    Every caller passes a value it holds (a tuple operand, a sequence, an
    item), so ``o`` is NULL, a tagged integer or an object: once the debug
    cache is known off, that is the answer, as pcc_gc_store_root reads
    headers. PCC_DEBUG_RUNTIME validates a value before reading its header,
    so it keeps the provenance probe; it was most of the 210 instructions
    with which dict.items() asked whether each key and value of a new pair
    can join a cycle.
    """
    if load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) == 0:
        return ptr_is_null(o) == 0 and is_tagged_int(o) == 0
    return pcc_gc_pointer_is_managed(o) != 0


def _ptr_is_tuple(o) -> bool:
    if not _ptr_can_have_header(o):
        return False
    return load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE


def _tuple_is_sane(tuple_ptr, code: int) -> bool:
    if ptr_is_null(tuple_ptr) != 0:
        return False
    if not _ptr_is_tuple(tuple_ptr):
        _debug_bad_container(tuple_ptr, code)
        return False
    length: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)
    if length < 0:
        _debug_bad_container(tuple_ptr, code)
        return False
    if length > _TUPLE_MOST_ITEMS:
        _debug_bad_container(tuple_ptr, code)
        return False
    return True


def _tuple_item_can_participate_in_cycle(item, depth: int = 0) -> int:
    if ptr_is_null(item) != 0:
        return 0
    if is_tagged_int(item) != 0:
        return 0
    if not _ptr_can_have_header(item):
        return 0

    tag: int = load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag <= PY_TYPE_STR:
        return 0
    if tag >= PY_TYPE_USER:
        return 1
    if tag == PY_TYPE_LIST or tag == PY_TYPE_DICT or tag == PY_TYPE_SET or tag == PY_TYPE_FUNC:
        return 1
    if tag == PY_TYPE_CLASS or tag == PY_TYPE_INSTANCE or tag == PY_TYPE_EXC or tag == PY_TYPE_ITER or tag == PY_TYPE_GEN:
        return 1
    if tag == PY_TYPE_COROUTINE or tag == PY_TYPE_MEMORYVIEW or tag == PY_TYPE_WEAKREF:
        return 1
    if (tag == PY_TYPE_THREAD or tag == PY_TYPE_TASK or tag == PY_TYPE_CONTINUATION
            or tag == PY_TYPE_VIRTUAL_THREAD or tag == PY_TYPE_VTHREAD_CHANNEL
            or tag == PY_TYPE_DESCRIBED_LAYOUT or tag == PY_TYPE_FILE):
        return 1
    if tag == PY_TYPE_TUPLE:
        # A nonempty nested tuple can carry a cycle, including after a
        # later construction store. Do not inspect a mutable partial
        # tuple or lose a real edge beyond an arbitrary recursion limit.
        return 1 if load_i64(item, PYTUPLEOBJECT_LEN_OFFSET) > 0 else 0
    return 0


@c_abi_export("pcc_tuple_item_can_participate_in_cycle")
def pcc_tuple_item_can_participate_in_cycle(item) -> int:
    """Whether a tuple holding ``item`` needs tracking, as its constructors decide."""
    return _tuple_item_can_participate_in_cycle(item)


@c_abi_export("pcc_tuple_track_if_needed")
def _tuple_track_if_needed(out, count: int) -> None:
    """Track a new tuple if one of its first ``count`` items can be in a cycle,
    after the lock of their list: the look at a nested tuple takes others."""
    index: int = 0
    while index < count:
        value = load_ptr(out, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)
        if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
            if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) > PY_TYPE_STR and _tuple_item_can_participate_in_cycle(value) != 0:
                py_gc_track(out)
                return
        index = index + 1


@c_abi_export("pcc_tuple_of_two")
def pcc_tuple_of_two(first, second):
    """A NEW tuple of two items, which takes the caller's reference to each,
    or NULL with an error, which has released them."""
    pair = py_tuple_new(2)
    if ptr_is_null(pair) != 0:
        py_decref(first)
        py_decref(second)
        return null()
    # Nobody else has the new tuple.
    store_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET, first)
    store_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE, second)
    _tuple_track_if_needed(pair, 2)
    return pair


# Stable image storage for the canonical zero-length immutable tuple.
# Header: refcount, packed little-endian type/flags, then signed length.
# It is never uniquely referenced, even through the C API.
define_global_i64_array("pcc_empty_tuple_storage", 1 << 60, (PY_FLAG_IMMORTAL << 32) | PY_TYPE_TUPLE, 0)


@c_abi_export("py_tuple_new")
def py_tuple_new(n: int):
    if n < 0:
        n = 0
    if n == 0:
        return global_addr("pcc_empty_tuple_storage")
    if n > _TUPLE_MOST_ITEMS:
        _debug_bad_container(null(), -130)
        return null()
    bytes_total: int = PYTUPLEOBJECT_SIZE + n * 8          # OFFSET_ITEMS + n * SIZEOF_PTR
    t = pcc_gc_alloc(bytes_total, PY_TYPE_TUPLE, 0)
    if ptr_is_null(t):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))
        return null()
    store_i64(t, PYTUPLEOBJECT_LEN_OFFSET, n)             # len = n
    return t



define_global_i32("pcc_tuple_construction_error_map", 1)


@c_abi_export("py_tuple_of_values")
def py_tuple_of_values(items, count: int, given: int):
    """A NEW tuple of the ``count`` words at ``items``, 1 to 64 of them, or
    NULL with MemoryError.

    The caller gives its reference to the item ``i`` where bit ``i`` of
    ``given`` is set, whatever the answer is; the tuple takes a new one to
    each other item. pcc/proof/display_of_values.py.
    """
    made = py_tuple_new(count)
    index: int = 0
    if ptr_is_null(made) != 0:
        while index < count:
            if (logical_shift_right_i64(given, index) & 1) != 0:
                py_decref(load_ptr(items, index * C_POINTER_SIZE))
            index = index + 1
        return null()
    # Nobody else has the tuple before it is complete, and nothing here can
    # stop the thread, so the words are plain stores and the look at an item
    # decides at the end whether the collector gets the tuple.
    in_cycles: int = 0
    while index < count:
        item = load_ptr(items, index * C_POINTER_SIZE)
        if ptr_is_null(item) == 0 and is_tagged_int(item) == 0:
            if (logical_shift_right_i64(given, index) & 1) == 0:
                py_incref(item)
            if (in_cycles == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) > PY_TYPE_STR
                    and _tuple_item_can_participate_in_cycle(item) != 0):
                in_cycles = 1
        store_ptr(made, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE, item)
        index = index + 1
    if in_cycles != 0:
        py_gc_track(made)
    return made


def _tuple_owned_construction_failed(output) -> i64:
    error = stack_alloc(C_POINTER_SIZE)
    store_ptr(error, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_tuple_construction_error_map"), error)
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))
    py_tls_exc_swap_slot(error)
    pcc_gc_store_root(output, null())
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(error)
    return -1


@c_abi_export("py_tuple_from_owned_roots")
def py_tuple_from_owned_roots(sources, count: i64, output) -> i64:
    """Move nonempty distinct registered roots into a fresh tuple: 0 or -1.

    The address array and output root remain stable and registered for this
    call. Each consumed source becomes empty. Output owns every transferred
    child even on failure; caller cleanup retains all unconsumed sources.
    No lease is taken (the one collector). This construction-only ABI never
    mutates an existing/shared tuple.
    """
    if ptr_is_null(output) != 0 or count <= 0 or count > _TUPLE_MOST_ITEMS:
        py_runtime_error_if_unset(cstr("py_tuple_from_owned_roots"), cstr("invalid tuple construction roots"))
        return -1
    if ptr_is_null(load_ptr(output, 0)) == 0 or (count > 0 and ptr_is_null(sources) != 0):
        py_runtime_error_if_unset(cstr("py_tuple_from_owned_roots"), cstr("tuple construction requires empty output"))
        return -1
    # py_tuple_new initializes every slot before returning; publish its NEW
    # owner directly before the first parking operation.
    store_ptr(output, 0, py_tuple_new(count))
    if ptr_is_null(load_ptr(output, 0)) != 0:
        return _tuple_owned_construction_failed(output)
    stride: i64 = i64(C_POINTER_SIZE)
    items_offset: i64 = i64(PYTUPLEOBJECT_ITEMS_OFFSET)
    needs_track: i64 = 0
    owner = load_ptr(output, 0)
    index: i64 = 0
    # Plain loads and stores, without the process-wide graph lock. The one
    # collector never moves an object, so a root or item word is the
    # address itself. Nothing observes the move half done: the tuple is
    # untracked (no collector node reaches it) until it is complete, the
    # roots are scanned only in a stop, and no call below has a safepoint.
    # Eight threads building tuples spent most of their time on that lock.
    while index < count:
        source = load_ptr(sources, index * stride)
        value = load_ptr(source, 0)
        if (needs_track == 0 and ptr_is_null(value) == 0 and is_tagged_int(value) == 0
                and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) > PY_TYPE_STR
                and _tuple_item_can_participate_in_cycle(value) != 0):
            needs_track = 1
        store_ptr(ptr_add(owner, items_offset + index * stride), 0, value)
        store_ptr(source, 0, null())
        index += 1
    if needs_track != 0:
        py_gc_track(owner)
    return 0


@c_abi_export("py_tuple_from_static_items")
def py_tuple_from_static_items(items, count: int):
    """Build a tuple from a static ``[i0, i1, ...]`` pointer array.

    Every element is a compile-time constant -- a pooled immortal str object
    in the data segment, or a tagged small int -- so the array is immortal
    data and the loop needs no rooting.  The per-element path emitted one
    py_tuple_set_item plus the pin/store_root/unpin/release protocol around
    a temporary that was already a constant.
    """
    t = py_tuple_new(count)
    if ptr_is_null(t):
        return null()
    index: int = 0
    while index < count:
        py_tuple_set_item(t, index, load_ptr(items, index * 8))
        index = index + 1
    return t


@c_abi_export("py_tuple_from_list")
def py_tuple_from_list(lst):
    """tuple(lst) for what is typed as a list: an instance of a subclass is iterated."""
    if ptr_is_null(lst):
        return null()
    if load_i32(lst, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST:
        return _tuple_from_list(lst)
    return _tuple_from_iterable(lst)


def _tuple_collect_iterator(slots) -> int:
    # Slots own source, iterator, accumulated list, current item and output.
    pcc_gc_store_root_take(ptr_add(slots, 8), py_obj_iter(pcc_gc_load_ptr(null(), slots)))
    if ptr_is_null(load_ptr(slots, 8)):
        return 0
    pcc_gc_store_root_take(ptr_add(slots, 16), py_list_new(0))
    if ptr_is_null(load_ptr(slots, 16)):
        py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))
        return 0
    while True:
        item = py_obj_iter_next(pcc_gc_load_ptr(null(), ptr_add(slots, 8)))
        if ptr_is_null(item):
            if py_err_occurred() != 0:
                if py_exc_matches(py_current_exception(), py_exc_builtin_class(8)) == 0:
                    return 0
                py_clear_exception()
            break
        pcc_gc_store_root_take(ptr_add(slots, 24), item)
        py_list_append(pcc_gc_load_ptr(null(), ptr_add(slots, 16)),
                       pcc_gc_load_ptr(null(), ptr_add(slots, 24)))
        if py_err_occurred() != 0:
            return 0
        pcc_gc_store_root(ptr_add(slots, 24), null())
    pcc_gc_store_root_take(ptr_add(slots, 32), _tuple_from_list(load_ptr(slots, 16)))
    return 0 if ptr_is_null(load_ptr(slots, 32)) else 1


def _tuple_from_iterable(seq):
    # Explicit roots survive collections inside __iter__/__next__. A sixth
    # root preserves errors during owner cleanup.
    slots = stack_alloc(48)
    handles = stack_alloc(48)
    memset(slots, 0, 48)
    memset(handles, 0, 48)
    count: int = 0
    while count < 6:
        handle = pcc_gc_scheduler_root_register_handle(ptr_add(slots, count * 8))
        if ptr_is_null(handle):
            while count > 0:
                count = count - 1
                pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, count * 8))
            py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))
            return null()
        store_ptr(handles, count * 8, handle)
        count = count + 1
    pcc_gc_store_root(slots, seq)
    success: int = _tuple_collect_iterator(slots)
    if success == 0:
        pcc_gc_store_root(ptr_add(slots, 40), py_current_exception())
        py_clear_exception()
    # Release other owners while the result/error is still rooted.
    i: int = 0
    while i < 4:
        pcc_gc_store_root(ptr_add(slots, i * 8), null())
        i = i + 1
    result = null()
    if success != 0:
        result = pcc_gc_load_ptr(null(), ptr_add(slots, 32))
        py_incref(result)
    else:
        py_raise(pcc_gc_load_ptr(null(), ptr_add(slots, 40)))
    pcc_gc_store_root(ptr_add(slots, 32), null())
    pcc_gc_store_root(ptr_add(slots, 40), null())
    i = 0
    while i < 6:
        pcc_gc_scheduler_root_unregister_handle(load_ptr(handles, i * 8))
        i = i + 1
    return result


@c_abi_export("py_tuple_from_object")
def py_tuple_from_object(source):
    """NEW tuple(source): an exact tuple is its own copy, a list is copied in
    one step, and anything else is listed first, as for ``*args``."""
    if ptr_is_null(source):
        return null()
    if is_tagged_int(source) == 0:
        tag: int = load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if tag == PY_TYPE_TUPLE:
            py_incref(source)
            return source
        if tag == PY_TYPE_LIST:
            return _tuple_from_list(source)
    items = py_list_new(0)
    if ptr_is_null(items):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))
        return null()
    py_list_extend_items(items, source)
    out = null()
    if py_err_occurred() == 0:
        out = _tuple_from_list(items)
    # What ends with the list can run code: it starts without an exception.
    error = stack_alloc(C_POINTER_SIZE)
    store_ptr(error, 0, null())
    py_tls_exc_swap_slot(error)
    py_decref(items)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    return out


@c_abi_export("py_tuple_from_splat")
def py_tuple_from_splat(seq):
    if ptr_is_null(seq):
        return null()
    if is_tagged_int(seq):
        return _tuple_from_iterable(seq)
    if not _ptr_can_have_header(seq):
        return null()

    tag: int = load_i32(seq, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_LIST:
        return _tuple_from_list(seq)
    if tag != PY_TYPE_TUPLE:
        return _tuple_from_iterable(seq)
    # A tuple of its own: a caller fills in some of its items.
    count: int = load_i64(seq, PYTUPLEOBJECT_LEN_OFFSET)
    out = py_tuple_new(count)
    if ptr_is_null(out) == 0 and count > 0:
        pcc_gc_share_run(ptr_add(seq, PYTUPLEOBJECT_ITEMS_OFFSET), count, 1, ptr_add(out, PYTUPLEOBJECT_ITEMS_OFFSET))
        _tuple_track_if_needed(out, count)
    return out


@c_abi_export("py_tuple_loop_source")
def py_tuple_loop_source(value):
    """NEW exact tuple of what iterating over ``value`` gives: what a loop over
    a value typed ``tuple`` visits, and the arguments of a call ``f(*value)``.

    An exact tuple is retained. An instance of a subclass, such as a
    namedtuple, has another layout and may define __iter__: it is iterated.
    """
    if ptr_is_null(value) != 0:
        return null()
    if is_tagged_int(value) == 0:
        tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if tag == PY_TYPE_TUPLE:
            py_incref(value)
            return value
        if tag == PY_TYPE_LIST:
            return _tuple_from_list(value)
    return _tuple_from_iterable(value)


def _tuple_from_list(seq):
    """tuple(list): a copy of one state of a list other mutators may change.

    It copies in one transaction under the list's lock: the tuple is
    allocated before locking (an allocation can collect) and filled only if
    the list still has that length, else released and allocated again at
    the new length. Tracking is decided after unlocking, because the
    participation probe and tracking take other locks.
    """
    want: int = py_list_len(seq)
    out = null()
    done: int = 0
    while done == 0:
        out = py_tuple_new(want)
        if ptr_is_null(out):
            return null()
        pcc_list_lock(seq)
        n: int = load_i64(seq, PYLISTOBJECT_LENGTH_OFFSET)
        if n == want:
            if n > 0:
                pcc_gc_share_run(
                    load_ptr(seq, PYLISTOBJECT_ITEMS_OFFSET), n, 1, ptr_add(out, PYTUPLEOBJECT_ITEMS_OFFSET))
            done = 1
        want = n
        pcc_list_unlock(seq)
        if done == 0:
            py_decref(out)
    _tuple_track_if_needed(out, want)
    return out


@c_abi_export("py_tuple_set_item")
def py_tuple_set_item(tuple_ptr, i: int, item) -> None:
    if ptr_is_null(tuple_ptr) != 0:
        return
    tuple_len: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)
    if i < 0 or i >= tuple_len:
        return
    slot_offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + i * 8
    slot = ptr_add(tuple_ptr, slot_offset)
    # The tuple's own allocation initialized the collector.
    displaced = load_ptr(slot, 0)
    if ptr_is_null(item) != 0 or is_tagged_int(item) != 0:
        # Nothing to count, and nothing that a cycle could go through.
        store_ptr(slot, 0, item)
        if ptr_is_null(displaced) == 0:
            py_decref(displaced)
        return
    py_incref(item)
    store_ptr(slot, 0, item)
    # An already tracked tuple has nothing to decide; the participation test
    # probes the item's provenance.
    flags: int = load_i32(tuple_ptr, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_GC_TRACKED) == 0:
        if _tuple_item_can_participate_in_cycle(item) != 0:
            py_gc_track(tuple_ptr)
    # The old slot owner remains held until the replacement is published
    # and the tuple is registered. Its finalizer may collect or call back.
    if ptr_is_null(displaced) == 0:
        py_decref(displaced)


@c_abi_export("py_tuple_get")
def py_tuple_get(tuple_ptr, i: int):
    if ptr_is_null(tuple_ptr) != 0:
        return null()
    tuple_len: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)
    if i < 0:
        i = i + tuple_len
    if i < 0 or i >= tuple_len:
        # Non-raising: internal callers rely on the silent-NULL contract.
        # User-level t[i] subscripts route to py_tuple_getitem, which raises.
        return null()
    slot_offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + i * 8
    v = pcc_gc_load_ptr(tuple_ptr, ptr_add(tuple_ptr, slot_offset))
    py_incref(v)
    return v


@c_abi_export("py_tuple_get_known")
def py_tuple_get_known(tuple_ptr, i: int):
    # Adapter-only helper: generated function-call ABI args are known tuples.
    # Keep py_tuple_get's owned-ref result but skip its defensive shape checks.
    if ptr_is_null(tuple_ptr) != 0:
        return null()
    tuple_len: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)
    if i < 0:
        i = i + tuple_len
    if i < 0 or i >= tuple_len:
        return null()
    slot_offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + i * 8
    v = pcc_gc_load_ptr(tuple_ptr, ptr_add(tuple_ptr, slot_offset))
    py_incref(v)
    return v


_UNPACK_ROOTS = 8


@c_abi_export("py_unpack_into_roots")
def py_unpack_into_roots(source, roots, count: int, owned: int) -> int:
    """Unpack an exact tuple or list of ``count`` items into ``count`` roots.

    ``roots`` has the addresses of the roots. Bit ``i`` of ``owned`` says that
    root ``i`` owns its old value, which is then released; another old value
    is borrowed. Answers 1, or 0 with nothing changed: the caller then takes
    any other source through its iterator and reports another length.

    The caller owns ``source`` until this returns. Every item gets its new
    owner first, a list's under the list's lock, and the roots change after
    that: the release of an old value may run a finalizer, which can change
    the list and any object, but not these items.
    """
    if ptr_is_null(source) != 0 or is_tagged_int(source) != 0 or count > _UNPACK_ROOTS:
        return 0
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        return 0
    tag: int = load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    taken = stack_alloc(_UNPACK_ROOTS * C_POINTER_SIZE)
    index: int = 0
    if tag == PY_TYPE_TUPLE:
        if load_i64(source, PYTUPLEOBJECT_LEN_OFFSET) != count:
            return 0
        while index < count:
            item = pcc_gc_load_ptr(source, ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
            py_incref(item)
            store_ptr(taken, index * C_POINTER_SIZE, item)
            index = index + 1
    elif tag == PY_TYPE_LIST:
        pcc_list_lock(source)
        if load_i64(source, PYLISTOBJECT_LENGTH_OFFSET) != count:
            pcc_list_unlock(source)
            return 0
        items = load_ptr(source, PYLISTOBJECT_ITEMS_OFFSET)
        while index < count:
            item = pcc_gc_load_ptr(source, ptr_add(items, index * C_POINTER_SIZE))
            py_incref(item)
            store_ptr(taken, index * C_POINTER_SIZE, item)
            index = index + 1
        pcc_list_unlock(source)
    else:
        return 0
    py_unpack_store_roots(taken, roots, count, owned)
    return 1


@c_abi_export("py_unpack_store_roots")
def py_unpack_store_roots(taken, roots, count: int, owned: int) -> None:
    """Move the ``count`` owners in the words of ``taken`` into the roots.

    ``roots`` and ``owned`` are those of py_unpack_into_roots. The caller has
    made every owner before, and keeps none.
    """
    index: int = 0
    while index < count:
        root = load_ptr(roots, index * C_POINTER_SIZE)
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root_take(root, load_ptr(taken, index * C_POINTER_SIZE))
        else:
            store_ptr(root, 0, load_ptr(taken, index * C_POINTER_SIZE))
        index = index + 1


@c_abi_export("py_tuple_getitem")
def py_tuple_getitem(tuple_ptr, i: int):
    # t[i] subscript: like py_tuple_get but raises IndexError on out-of-range so
    # try/except can catch it. py_tuple_get stays non-raising for other
    # callers. Negative indices normalize.
    if ptr_is_null(tuple_ptr) != 0:
        return null()
    if load_i32(tuple_ptr, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        # The static type tuple also covers a namedtuple or another subclass.
        return py_obj_getitem_i64(tuple_ptr, i)
    tuple_len: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)
    if i < 0:
        i = i + tuple_len
    if i < 0 or i >= tuple_len:
        py_raise_owned(py_exc_new(5, cstr("tuple index out of range")))  # PY_EXC_INDEXERROR
        return null()
    slot_offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + i * 8
    v = pcc_gc_load_ptr(tuple_ptr, ptr_add(tuple_ptr, slot_offset))
    py_incref(v)
    return v


@c_abi_export("py_tuple_field")
def py_tuple_field(value, i: int):
    """Item ``i`` of the tuple that ``value`` is or, as an instance of a
    subclass, holds: a field of a namedtuple. A ``__getitem__`` of the class
    is not asked. The caller has checked that ``value`` is a tuple."""
    return py_tuple_getitem(py_tuple_payload(value), i)


def _namedtuple_decline():
    """NEW None asks the Python binder to handle this call."""
    sentinel = global_load_ptr("py_None")
    py_incref(sentinel)
    return sentinel


@c_abi_export("py_namedtuple_values")
def py_namedtuple_values(fields, defaults, args, keywords):
    """Bind the private *args and **keywords of a namedtuple constructor.

    The factory supplies a tuple of distinct field names and the trailing
    defaults. Do not pop keys: an error needs the original arguments. Only
    exact string keys can be inspected without running Python twice.
    """
    if (not _ptr_is_tuple(fields) or not _ptr_is_tuple(defaults) or not _ptr_is_tuple(args)
            or not _ptr_can_have_header(keywords)
            or load_i32(keywords, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT):
        return _namedtuple_decline()
    total: int = py_tuple_len(fields)
    required: int = total - py_tuple_len(defaults)
    given: int = py_tuple_len(args)
    remaining: int = py_dict_len(keywords)
    if required < 0 or given + remaining > total or given + remaining < required:
        return _namedtuple_decline()
    if given == total:
        py_incref(args)
        return args
    # The keyword dict is fresh and private. A hole or subclassed key
    # leaves all equality and hashing callbacks to the ordinary binder.
    index: int = 0
    while index < remaining:
        key = py_dict_entry_key_at(keywords, index)
        if ptr_is_null(key) != 0:
            return _namedtuple_decline()
        plain: bool = _ptr_can_have_header(key) and load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR
        py_decref(key)
        if not plain:
            return _namedtuple_decline()
        index += 1
    result = py_tuple_new(total)
    if ptr_is_null(result) != 0:
        return null()
    index = 0
    while index < total:
        item = null()
        if index < given:
            item = py_tuple_get_known(args, index)
        elif remaining:
            field = py_tuple_get_known(fields, index)
            item = py_dict_get(keywords, field)
            py_decref(field)
            if ptr_is_null(item) == 0:
                remaining -= 1
            elif py_err_occurred() != 0:
                py_decref(result)
                return null()
        if ptr_is_null(item) != 0:
            if index < required:
                py_decref(result)
                return _namedtuple_decline()
            item = py_tuple_get_known(defaults, index - required)
        # The tuple owns each getter's NEW reference immediately. Allocation
        # zeroes unfilled slots, so releasing a prefix is safe on every exit.
        store_ptr(result, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE, item)
        index += 1
    if remaining:
        py_decref(result)
        return _namedtuple_decline()
    _tuple_track_if_needed(result, total)
    return result


@c_abi_export("py_tuple_len")
def py_tuple_len(tuple_ptr) -> int:
    """Bounded scalar leaf, verified by codegen.runtime_call_effects."""
    if ptr_is_null(tuple_ptr) != 0:
        return 0
    return load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)


def _tuple_method_scan(tuple_ptr, item, start, stop, want_first: int) -> int:
    if ptr_is_null(tuple_ptr) != 0:
        return -1 if want_first != 0 else 0
    tuple_slot = stack_alloc(8)
    query_slot = stack_alloc(8)
    element_slot = stack_alloc(8)
    store_ptr(tuple_slot, 0, tuple_ptr)
    store_ptr(query_slot, 0, item)

    tuple_ptr = load_ptr(tuple_slot, 0)
    length: int = py_tuple_len(tuple_ptr)
    lo: int = 0
    hi: int = length
    if ptr_is_null(start) == 0 or ptr_is_null(stop) == 0:
        if ptr_is_null(start) == 0:
            lo = py_search_bound_i64(start)
            if py_err_occurred() != 0:
                return -1
        if ptr_is_null(stop) == 0:
            hi = py_search_bound_i64(stop)
            if py_err_occurred() != 0:
                return -1
        if lo < 0:
            lo = lo + length
            if lo < 0:
                lo = 0
        if hi < 0:
            hi = hi + length
            if hi < 0:
                hi = 0
        if hi > length:
            hi = length

    count: int = 0
    i: int = lo
    while i < hi:
        tuple_ptr = load_ptr(tuple_slot, 0)
        item = load_ptr(query_slot, 0)
        element = py_tuple_get(tuple_ptr, i)
        store_ptr(element_slot, 0, element)
        store_ptr(element_slot, 0, element)
        equal: int = py_obj_eq(element, item)
        tuple_ptr = load_ptr(tuple_slot, 0)
        item = load_ptr(query_slot, 0)
        element = load_ptr(element_slot, 0)
        py_decref(element)
        if py_err_occurred() != 0:
            return -1 if want_first != 0 else 0
        if equal != 0:
            if want_first != 0:
                return i
            count = count + 1
        i = i + 1
    if want_first != 0:
        return -1
    return count


@c_abi_export("py_tuple_count")
def py_tuple_count(tuple_ptr, item) -> int:
    return _tuple_method_scan(tuple_ptr, item, null(), null(), 0)


@c_abi_export("py_tuple_index")
def py_tuple_index(tuple_ptr, item) -> int:
    result: int = _tuple_method_scan(tuple_ptr, item, null(), null(), 1)
    if result >= 0:
        return result
    if py_err_occurred() != 0:
        return -1
    py_raise_owned(py_exc_new(2, cstr("tuple.index(x): x not in tuple")))
    return -1


@c_abi_export("py_tuple_index_range")
def py_tuple_index_range(tuple_ptr, item, start, stop) -> int:
    result: int = _tuple_method_scan(tuple_ptr, item, start, stop, 1)
    if result >= 0:
        return result
    if py_err_occurred() != 0:
        return -1
    py_raise_owned(py_exc_new(2, cstr("tuple.index(x): x not in tuple")))
    return -1


@c_abi_export("py_tuple_concat")
def py_tuple_concat(a, b):
    if not _tuple_is_sane(a, -135):
        return null()
    if not _tuple_is_sane(b, -136):
        return null()
    left: int = load_i64(a, PYTUPLEOBJECT_LEN_OFFSET)
    right: int = load_i64(b, PYTUPLEOBJECT_LEN_OFFSET)
    # With nothing to add, the other tuple is the result, as in CPython.
    if left == 0:
        py_incref(b)
        return b
    if right == 0:
        py_incref(a)
        return a
    out = _tuple_new_or_raise(left + right)
    if ptr_is_null(out):
        return null()
    # The items of a tuple do not change, so no lock keeps them.
    items = ptr_add(out, PYTUPLEOBJECT_ITEMS_OFFSET)
    pcc_gc_share_run(ptr_add(a, PYTUPLEOBJECT_ITEMS_OFFSET), left, 1, items)
    pcc_gc_share_run(ptr_add(b, PYTUPLEOBJECT_ITEMS_OFFSET), right, 1, ptr_add(items, left * C_POINTER_SIZE))
    _tuple_track_if_needed(out, left + right)
    return out


def _tuple_new_or_raise(count: int):
    """py_tuple_new with a MemoryError when no tuple is that long."""
    out = null()
    if count <= _TUPLE_MOST_ITEMS:
        out = py_tuple_new(count)
    if ptr_is_null(out) != 0 and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))
    return out


@c_abi_export("py_tuple_repeat")
def py_tuple_repeat(tuple_ptr, count: int):
    if not _tuple_is_sane(tuple_ptr, -137):
        return null()
    length: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)
    if count == 1 or length == 0:
        py_incref(tuple_ptr)
        return tuple_ptr
    if count <= 0:
        return py_tuple_new(0)
    total: int = _TUPLE_MOST_ITEMS + 1
    if count <= _TUPLE_MOST_ITEMS // length:
        total = length * count
    out = _tuple_new_or_raise(total)
    if ptr_is_null(out):
        return null()
    pcc_gc_share_run(ptr_add(tuple_ptr, PYTUPLEOBJECT_ITEMS_OFFSET), length, count, ptr_add(out, PYTUPLEOBJECT_ITEMS_OFFSET))
    _tuple_track_if_needed(out, length)
    return out
