"""Objects that frames may point to, also into their middle, without a count.

The count of such an object has the references that memory holds: the words of
other objects, of globals, of whatever outlives a frame. Compiled code keeps it
when it writes a pointer to memory. What a frame or a register holds is not
counted, so an object whose count is zero may still be in use. It is *listed*,
and `settle` decides: it reads the stacks that the language names, takes every
word that points into an object for a pointer, and frees the listed objects
that neither memory nor a stack refers to, with what only they referred to.
Cycles are left to the collector, which sees a listed or held object as one
with references from outside. freestanding_gc_deferred_counts.py counts.

A pointer is the address of a byte of an object behind its header. The span
table of the allocator says which object that is, so a pointer has one word and
may point anywhere into the object. Memory that is no object of this kind, such
as static data, has no count, and a pointer to it needs none.

The words of an object are those of pcc/ir/objects.py: the count, the header
of the runtime, the descriptor, the number of elements, and then the elements.
The words of a descriptor:

    0  3, the version
    1  the bytes before the elements, 32
    2  the bytes of an element
    3  the words at the start of an element that the mask is about; 0 without pointers
    4, 5  the language's own
    6  the mask: bit n says that word n of an element is a pointer

The bits of a count:

    0-39  references from memory, but not from the object itself
    40    listed: `settle` looks at the object
    41    held: a stack refers to it. Set only during `settle`.
    42    watched: the language wants to know before the object goes

Counts are not atomic. One thread at a time may use the objects of a process;
handing them to another thread is the language's business, and a thread that
waits in the system must say so (pcc_thread_blocking_enter).
"""

__pcc_runtime_port__ = True
# As in py_obj.py, an annotated int is a native word here.

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_GC_DEALLOCATING, PY_FLAG_GC_TRACKED, PY_TYPE_DESCRIBED_LAYOUT, PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
)
from pcc.unsafe import (
    atomic_load_i32, atomic_rmw_i32, atomic_store_i64, call_i64_ptr1, define_global_i32, define_global_i64,
    define_global_ptr_null, global_addr, global_load_ptr, global_store_ptr, load_i32, load_i64,
    load_ptr, logical_shift_right_i64, memset, null, page_alloc, ptr_add, ptr_diff, ptr_is_null,
    store_i32, store_i64, store_ptr,
)

pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
pcc_gc_safepoint = extern("pcc_gc_safepoint", (), c_void)
pcc_gc_collect = extern("pcc_gc_collect", (c_int64,), c_int64)
pcc_gc_note_alloc = extern("pcc_gc_note_alloc", (c_int64,), c_void)
pcc_gc_fix_backend = extern("pcc_gc_fix_backend", (), c_void)
pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_gc_cycle_full_end_concurrent = extern("pcc_gc_cycle_full_end_concurrent", (), c_void)
pcc_gc_granule_span = extern("pcc_gc_granule_span", (c_ptr,), c_ptr)
pcc_allocator_alloc_object = extern("pcc_allocator_alloc_object", (c_int64,), c_ptr)
pcc_allocator_object_publish_fresh = extern("pcc_allocator_object_publish_fresh", (c_ptr,), c_int64)
pcc_allocator_lock_acquire = extern("pcc_allocator_lock_acquire", (), c_void)
pcc_allocator_lock_release = extern("pcc_allocator_lock_release", (), c_void)
pcc_allocator_granule_radix_leaf_slot_locked = extern(
    "pcc_allocator_granule_radix_leaf_slot_locked", (c_int64,), c_ptr
)
pcc_rt_deferred_push = extern("pcc_rt_deferred_push", (c_ptr, c_ptr, c_ptr, c_ptr), c_void)
pcc_rt_deferred_list = extern("pcc_rt_deferred_list", (c_ptr,), c_void)
pcc_rt_deferred_owner = extern("pcc_rt_deferred_owner", (c_int64,), c_ptr)
pcc_rt_deferred_release = extern("pcc_rt_deferred_release", (c_ptr, c_int64), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)

_VERSION = 3
_DESCRIPTOR = 16
_ELEMENTS = 24
_FIRST = 32
_STRIDE = 16
_WORDS = 24
_MASK = 48

_REFERENCES = 1099511627775
_LISTED = 1099511627776
_HELD = 2199023255552
_WATCHED = 4398046511104

# Words of the allocator: a cell's origin, and a span, whose third kind is
# this module's (freestanding_gc_deferred_counts.py).
_ORIGIN = -32
_MAPPED_BASE = -40
_SPAN_STRIDE = 8
_SPAN_BASE = 16
_SPAN_COUNT = 24
_LARGE = 3
_SPAN_BYTES = 128

define_global_i32("pcc_deferred_ready", 0)
define_global_i64("pcc_deferred_allocated", 0)
define_global_i64("pcc_deferred_freed", 0)
define_global_i64("pcc_deferred_objects", 0)
define_global_i64("pcc_deferred_objects_freed", 0)
define_global_ptr_null("pcc_deferred_holds")
define_global_i64("pcc_deferred_holds_count", 0)
define_global_i64("pcc_deferred_holds_room", 0)
define_global_ptr_null("pcc_deferred_spare_spans")
define_global_ptr_null("pcc_deferred_notice")


def _prepare() -> None:
    """Before the first object: fix the collector and end its thread."""
    pcc_current_thread_id()
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"), 0, "acquire") == 0:
        pcc_gc_fix_backend()
    pcc_gc_cycle_full_end_concurrent()
    store_i32(global_addr("pcc_deferred_ready"), 0, 1)


# Large objects ------------------------------------------------------------------


def _bind(span, base, size: int) -> int:
    """Let every page of a mapping name the span; or none, for the span null."""
    key: int = logical_shift_right_i64(ptr_diff(base, null()), 12)
    last: int = key + (size + 4095) // 4096
    bits: int = ptr_diff(span, null())
    while key < last:
        slot = pcc_allocator_granule_radix_leaf_slot_locked(key)
        if ptr_is_null(slot) != 0:
            return 0
        atomic_store_i64(slot, 0, bits, "release")
        key = key + 1
    return 1


def _large(made) -> int:
    """Make the addresses inside of a large object known."""
    base = load_ptr(made, _MAPPED_BASE)
    size: int = load_i64(made, _ORIGIN)
    pcc_allocator_lock_acquire()
    span = global_load_ptr("pcc_deferred_spare_spans")
    if ptr_is_null(span) == 0:
        global_store_ptr("pcc_deferred_spare_spans", load_ptr(span, 0))
    else:
        room = page_alloc(65536)
        if ptr_is_null(room) != 0:
            pcc_allocator_lock_release()
            return 0
        at: int = _SPAN_BYTES
        while at < 65536:
            store_ptr(room, at, global_load_ptr("pcc_deferred_spare_spans"))
            global_store_ptr("pcc_deferred_spare_spans", ptr_add(room, at))
            at = at + _SPAN_BYTES
        span = room
    store_i64(span, 0, _LARGE)
    store_i64(span, _SPAN_STRIDE, size)
    store_ptr(span, _SPAN_BASE, base)
    store_ptr(span, _SPAN_COUNT, made)
    done: int = _bind(span, base, size)
    pcc_allocator_lock_release()
    return done


@c_abi_export("pcc_rt_deferred_gone")
def pcc_rt_deferred_gone(dead) -> None:
    """Whoever frees an object with a descriptor says so before. Its memory
    does not count any more, and the addresses of a large one name nothing."""
    descriptor = load_ptr(dead, _DESCRIPTOR)
    if load_i64(descriptor, 0) != _VERSION:
        return
    freed: int = _FIRST + load_i64(descriptor, _STRIDE) * load_i64(dead, _ELEMENTS)
    store_i64(global_addr("pcc_deferred_freed"), 0, load_i64(global_addr("pcc_deferred_freed"), 0) + freed)
    store_i64(global_addr("pcc_deferred_objects_freed"), 0, load_i64(global_addr("pcc_deferred_objects_freed"), 0) + 1)
    if load_i64(dead, _ORIGIN) < 0:
        return
    pcc_allocator_lock_acquire()
    span = pcc_gc_granule_span(dead)
    if ptr_is_null(span) == 0 and load_i64(span, 0) == _LARGE:
        _bind(null(), load_ptr(span, _SPAN_BASE), load_i64(span, _SPAN_STRIDE))
        store_ptr(span, 0, global_load_ptr("pcc_deferred_spare_spans"))
        global_store_ptr("pcc_deferred_spare_spans", span)
    pcc_allocator_lock_release()


# Objects ------------------------------------------------------------------------


@c_abi_export("pcc_rt_deferred_alloc")
def pcc_rt_deferred_alloc(descriptor, elements: int, clean: int) -> c_ptr:
    """A listed object, or null. Its elements are zeros if it has pointers or
    `clean` is not 0."""
    if load_i32(global_addr("pcc_deferred_ready"), 0) == 0:
        _prepare()
    size: int = _FIRST + load_i64(descriptor, _STRIDE) * elements
    made = pcc_allocator_alloc_object(size)
    if ptr_is_null(made) != 0:
        return null()
    pcc_gc_note_alloc(size)
    if clean != 0 or load_i64(descriptor, _WORDS) != 0:
        memset(made, 0, size)
    store_ptr(made, _DESCRIPTOR, descriptor)
    store_i64(made, _ELEMENTS, elements)
    store_i32(made, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_DESCRIBED_LAYOUT)
    store_i32(made, PYOBJECTHEADER_FLAGS_OFFSET, 0)
    store_i64(made, 0, _LISTED)
    published: int = pcc_allocator_object_publish_fresh(made)
    if published == 0:
        # A large mapping: the index of managed addresses knows it instead.
        published = pcc_gc_pointer_register(made)
        if published >= 0 and _large(made) == 0:
            published = -1
    if published < 0:
        pcc_platform_abort()
    first: int = ptr_diff(made, null())
    if first < load_i64(global_addr("pcc_deferred_low"), 0):
        store_i64(global_addr("pcc_deferred_low"), 0, first)
    if first + size > load_i64(global_addr("pcc_deferred_high"), 0):
        store_i64(global_addr("pcc_deferred_high"), 0, first + size)
    store_i64(global_addr("pcc_deferred_allocated"), 0, load_i64(global_addr("pcc_deferred_allocated"), 0) + size)
    store_i64(global_addr("pcc_deferred_objects"), 0, load_i64(global_addr("pcc_deferred_objects"), 0) + 1)
    pcc_rt_deferred_list(made)
    return made


@c_abi_export("pcc_rt_deferred_watch")
def pcc_rt_deferred_watch(o, watched: int) -> None:
    """Whether the language wants to know before this object goes."""
    count: int = load_i64(o, 0) & ~_WATCHED
    if watched != 0:
        count = count | _WATCHED
    if (count & (_REFERENCES | _LISTED)) == 0:
        count = count | _LISTED
        pcc_rt_deferred_list(o)
    store_i64(o, 0, count)


@c_abi_export("pcc_rt_deferred_on_notice")
def pcc_rt_deferred_on_notice(function) -> None:
    """`function(object)` is asked about a watched object without references
    during `settle`. It answers 0 to let the object go, and allocates and
    writes nothing that is counted."""
    global_store_ptr("pcc_deferred_notice", function)


# Settling -----------------------------------------------------------------------


def _hold(ranges, pairs: int) -> None:
    low: int = load_i64(global_addr("pcc_deferred_low"), 0)
    high: int = load_i64(global_addr("pcc_deferred_high"), 0)
    index: int = 0
    while index < pairs:
        at = load_ptr(ranges, index * 16)
        end: int = ptr_diff(load_ptr(ranges, index * 16 + 8), at)
        offset: int = 0
        while offset < end:
            word: int = load_i64(at, offset)
            if word >= low and word < high:
                o = pcc_rt_deferred_owner(word)
                if ptr_is_null(o) == 0:
                    count: int = load_i64(o, 0)
                    if (count & _HELD) == 0:
                        store_i64(o, 0, count | _HELD)
                        pcc_rt_deferred_push(
                            global_addr("pcc_deferred_holds"), global_addr("pcc_deferred_holds_count"),
                            global_addr("pcc_deferred_holds_room"), o,
                        )
            offset = offset + 8
        index = index + 1


def _end(dead) -> None:
    """Free an object that nothing refers to, and count what it referred to."""
    descriptor = load_ptr(dead, _DESCRIPTOR)
    words: int = load_i64(descriptor, _WORDS)
    stride: int = load_i64(descriptor, _STRIDE)
    elements: int = load_i64(dead, _ELEMENTS)
    if words != 0:
        mask: int = load_i64(descriptor, _MASK)
        element = ptr_add(dead, _FIRST)
        left: int = elements
        while left > 0:
            word: int = 0
            while word < words:
                if (word & 63) == 0:
                    mask = load_i64(descriptor, _MASK + (word // 64) * 8)
                if (mask & 1) != 0:
                    value: int = load_i64(element, word * 8)
                    if value != 0:
                        pcc_rt_deferred_release(dead, value)
                mask = logical_shift_right_i64(mask, 1)
                word = word + 1
            element = ptr_add(element, stride)
            left = left - 1
        if (load_i32(dead, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_TRACKED) != 0:
            py_gc_untrack(dead)
    pcc_rt_deferred_gone(dead)
    store_i64(dead, 0, 0)
    atomic_rmw_i32("or", dead, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_GC_DEALLOCATING, "release")
    pcc_gc_free_object_memory(dead)


def _decide() -> None:
    """Every listed object stays on the list, leaves it, or goes."""
    notice = global_load_ptr("pcc_deferred_notice")
    count_word = global_addr("pcc_deferred_list_count")
    index: int = 0
    kept: int = 0
    while index < load_i64(count_word, 0):
        items = global_load_ptr("pcc_deferred_list")
        o = load_ptr(items, index * 8)
        index = index + 1
        count: int = load_i64(o, 0)
        if (count & _HELD) != 0:
            store_ptr(items, kept * 8, o)
            kept = kept + 1
        elif (count & _REFERENCES) != 0:
            store_i64(o, 0, count & ~_LISTED)
            if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_TRACKED) == 0 and (
                load_i64(load_ptr(o, _DESCRIPTOR), _WORDS) != 0
            ):
                py_gc_track(o)
        elif (count & _WATCHED) != 0 and ptr_is_null(notice) == 0 and call_i64_ptr1(notice, o) != 0:
            store_ptr(items, kept * 8, o)
            kept = kept + 1
        else:
            _end(o)
    store_i64(count_word, 0, kept)


def _let_go() -> None:
    """Take the marks of the stacks away again."""
    items = global_load_ptr("pcc_deferred_holds")
    left: int = load_i64(global_addr("pcc_deferred_holds_count"), 0)
    while left > 0:
        left = left - 1
        o = load_ptr(items, left * 8)
        count: int = load_i64(o, 0) & ~_HELD
        if (count & (_REFERENCES | _LISTED)) == 0:
            count = count | _LISTED
            pcc_rt_deferred_list(o)
        store_i64(o, 0, count)
    store_i64(global_addr("pcc_deferred_holds_count"), 0, 0)


@c_abi_export("pcc_rt_deferred_settle")
def pcc_rt_deferred_settle(ranges, pairs: int, cycles: int) -> int:
    """Decide about the listed objects. `ranges` are pairs of addresses, the
    start and the end of each piece of a stack in use. Then the collector gets
    its turn if it asked for one, or a full collection runs if `cycles` is not
    0. Returns the number of objects that stay on the list."""
    if load_i32(global_addr("pcc_deferred_ready"), 0) == 0:
        _prepare()
    _hold(ranges, pairs)
    _decide()
    if cycles != 0:
        pcc_gc_collect(2)
        _decide()
    elif atomic_load_i32(global_addr("pcc_gc_auto_step_pending"), 0, "acquire") != 0:
        pcc_gc_safepoint()
    _let_go()
    return load_i64(global_addr("pcc_deferred_list_count"), 0)
