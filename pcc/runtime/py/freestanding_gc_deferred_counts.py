"""The counts of objects that frames point to without one (py_deferred_counts.py).

Compiled code calls this for every pointer that it writes to memory, and the
collector does to find the object that a pointer is in, so nothing here parks,
polls or allocates managed memory.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import PY_TYPE_DESCRIBED_LAYOUT, PYOBJECTHEADER_TYPE_TAG_OFFSET
from pcc.unsafe import (
    call_void_ptr_i64_ptr, define_global_i64, define_global_ptr_null, free, global_addr, int_to_ptr, load_i32, load_i64,
    load_ptr, logical_shift_right_i64, malloc, memmove, memset, null, ptr_add, ptr_diff, ptr_is_null, stack_alloc,
    store_i64, store_ptr,
)

__pcc_freestanding__ = True

pcc_gc_granule_span = extern("pcc_gc_granule_span", (c_ptr,), c_ptr)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)

# An object: its descriptor, the number of its elements, then these. The
# descriptor (version 3): the length of the header, the bytes of an element,
# how many words at its start the mask is about, two words for the language,
# and the mask of the words that are pointers.
_DESCRIPTOR = 16
_ELEMENTS = 24
_FIRST = 32
_STRIDE = 16
_WORDS = 24
_MASK = 48
_REFERENCES = 1099511627775
_LISTED = 1099511627776
# Words of the allocator: a cell's state, and a span.
_COMPACT_PREFIX = 32
_COMPACT_STATE = -8
_STATE = -48
_LIVE = 5783538902897647428
_SPAN_STRIDE = 8
_SPAN_BASE = 16
_SPAN_COUNT = 24
_SPAN_PREFIX = 120
# A span of this kind is one large object: its mapping, whose bytes stand
# where others have their stride, and the object in place of the count.
_LARGE = 3

# No object of this kind is outside of these two addresses.
define_global_i64("pcc_deferred_low", 9223372036854775807)
define_global_i64("pcc_deferred_high", 0)
define_global_ptr_null("pcc_deferred_list")
define_global_i64("pcc_deferred_list_count", 0)
define_global_i64("pcc_deferred_list_room", 0)
# What is written between these two addresses, the stacks of the language, is
# a reference from a frame, which nobody counts.
define_global_i64("pcc_deferred_frames", 0)
define_global_i64("pcc_deferred_frames_end", 0)


@c_abi_export("pcc_rt_deferred_push")
def pcc_rt_deferred_push(items, count_word, room_word, item) -> None:
    """Put an address behind a growing table of them."""
    count: i64 = load_i64(count_word, 0)
    room: i64 = load_i64(room_word, 0)
    if count == room:
        more: i64 = room * 2
        if room == 0:
            more = 65536
        grown = malloc(more * 8)
        if ptr_is_null(grown) != 0:
            pcc_platform_abort()
        old = load_ptr(items, 0)
        if ptr_is_null(old) == 0:
            memmove(grown, old, count * 8)
            free(old)
        store_ptr(items, 0, grown)
        store_i64(room_word, 0, more)
    store_ptr(load_ptr(items, 0), count * 8, item)
    store_i64(count_word, 0, count + 1)


@c_abi_export("pcc_rt_deferred_list")
def pcc_rt_deferred_list(o) -> None:
    """Have the next settling look at an object."""
    pcc_rt_deferred_push(
        global_addr("pcc_deferred_list"), global_addr("pcc_deferred_list_count"),
        global_addr("pcc_deferred_list_room"), o,
    )


@c_abi_export("pcc_rt_deferred_owner")
def pcc_rt_deferred_owner(address: i64) -> c_ptr:
    """The object that has this byte behind its header, or null."""
    if address < load_i64(global_addr("pcc_deferred_low"), 0):
        return null()
    if address >= load_i64(global_addr("pcc_deferred_high"), 0):
        return null()
    at = int_to_ptr(address)
    span = pcc_gc_granule_span(at)
    if ptr_is_null(span) != 0:
        return null()
    kind: i64 = load_i64(span, 0)
    found = null()
    if kind == 1:
        prefix: i64 = load_i64(span, _SPAN_PREFIX)
        offset: i64 = ptr_diff(at, load_ptr(span, _SPAN_BASE)) - prefix
        if offset < 0:
            return null()
        stride: i64 = load_i64(span, _SPAN_STRIDE)
        number: i64 = offset // stride
        inside: i64 = offset - number * stride
        if number >= load_i64(span, _SPAN_COUNT) or inside < _FIRST or inside >= stride - prefix:
            return null()
        found = int_to_ptr(address - inside)
        state: i64 = _STATE
        if prefix == _COMPACT_PREFIX:
            state = _COMPACT_STATE
        if load_i64(found, state) != _LIVE:
            return null()
    elif kind == _LARGE:
        found = load_ptr(span, _SPAN_COUNT)
        if ptr_diff(at, found) < _FIRST:
            return null()
    else:
        return null()
    if load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DESCRIBED_LAYOUT:
        return null()
    return found


@c_abi_export("pcc_rt_deferred_within")
def pcc_rt_deferred_within(o, place) -> i64:
    """Whether an address is in an object. A pointer from an object to itself
    keeps nothing alive, so it does not count."""
    offset: i64 = ptr_diff(place, o)
    if offset < 0:
        return 0
    if offset < _FIRST + load_i64(load_ptr(o, _DESCRIPTOR), _STRIDE) * load_i64(o, _ELEMENTS):
        return 1
    return 0


@c_abi_export("pcc_rt_deferred_retain")
def pcc_rt_deferred_retain(place, address: i64) -> None:
    """Memory has one more pointer to this address, at `place`."""
    o = pcc_rt_deferred_owner(address)
    if ptr_is_null(o) == 0 and pcc_rt_deferred_within(o, place) == 0:
        store_i64(o, 0, load_i64(o, 0) + 1)


@c_abi_export("pcc_rt_deferred_release")
def pcc_rt_deferred_release(place, address: i64) -> None:
    """Memory has one pointer less to this address, at `place`."""
    o = pcc_rt_deferred_owner(address)
    if ptr_is_null(o) != 0 or pcc_rt_deferred_within(o, place) != 0:
        return
    count: i64 = load_i64(o, 0) - 1
    if (count & (_REFERENCES | _LISTED)) == 0:
        count = count | _LISTED
        pcc_rt_deferred_list(o)
    store_i64(o, 0, count)


@c_abi_export("pcc_rt_deferred_in_frame")
def pcc_rt_deferred_in_frame(at) -> i64:
    """Whether this is an address in a stack of the language."""
    place: i64 = ptr_diff(at, null())
    if place >= load_i64(global_addr("pcc_deferred_frames"), 0) and (
        place < load_i64(global_addr("pcc_deferred_frames_end"), 0)
    ):
        return 1
    return 0


@c_abi_export("pcc_rt_deferred_store")
def pcc_rt_deferred_store(slot, address: i64) -> None:
    """Write a pointer to memory in place of the one that is there."""
    if pcc_rt_deferred_in_frame(slot) != 0:
        store_i64(slot, 0, address)
        return
    old: i64 = load_i64(slot, 0)
    if old == address:
        return
    if address != 0:
        pcc_rt_deferred_retain(slot, address)
    store_i64(slot, 0, address)
    if old != 0:
        pcc_rt_deferred_release(slot, old)


@c_abi_export("pcc_rt_deferred_count")
def pcc_rt_deferred_count(descriptor, target, source, first: i64, size: i64) -> None:
    """Count what a move of bytes is about to do. `first` says where in an
    element they begin. Without a source, the target gets no pointers; without
    a target, it has none."""
    words: i64 = load_i64(descriptor, _WORDS)
    if words == 0:
        return
    stride: i64 = load_i64(descriptor, _STRIDE)
    place: i64 = first % stride
    slot = null()
    offset: i64 = 0
    while offset < size:
        word: i64 = place // 8
        if word >= words:
            offset = offset + stride - place
            place = 0
            continue
        mask: i64 = load_i64(descriptor, _MASK + (word // 64) * 8)
        if (logical_shift_right_i64(mask, word & 63) & 1) != 0:
            if ptr_is_null(target) == 0:
                slot = ptr_add(target, offset)
            if ptr_is_null(source) == 0:
                new: i64 = load_i64(source, offset)
                if new != 0:
                    pcc_rt_deferred_retain(slot, new)
            if ptr_is_null(target) == 0:
                old: i64 = load_i64(target, offset)
                if old != 0:
                    pcc_rt_deferred_release(slot, old)
        offset = offset + 8
        place = place + 8
        if place >= stride:
            place = 0


@c_abi_export("pcc_rt_deferred_move")
def pcc_rt_deferred_move(descriptor, target, source, elements: i64) -> None:
    """Move elements, which can overlap their target."""
    if ptr_diff(target, source) == 0 or elements == 0:
        return
    size: i64 = load_i64(descriptor, _STRIDE) * elements
    if pcc_rt_deferred_in_frame(target) == 0:
        pcc_rt_deferred_count(descriptor, target, source, 0, size)
    memmove(target, source, size)


@c_abi_export("pcc_rt_deferred_clear")
def pcc_rt_deferred_clear(descriptor, target, elements: i64) -> None:
    """Make elements zero."""
    if elements == 0:
        return
    size: i64 = load_i64(descriptor, _STRIDE) * elements
    if pcc_rt_deferred_in_frame(target) == 0:
        pcc_rt_deferred_count(descriptor, target, null(), 0, size)
    memset(target, 0, size)


@c_abi_export("pcc_gc_deferred_visit_slots_slice")
def pcc_gc_deferred_visit_slots_slice(owner, cursor: i64, limit: i64, visitor, context, state_out) -> i64:
    """The pointers of an object, for the collector (freestanding_gc_described_layout.py).

    An ordinal is a word of an element that the mask is about. The visitor
    sees a cell with the object that the word points into. A word that is no
    pointer, or that points into no other such object, counts as examined. A cell
    that the visitor cleared clears the word.
    """
    descriptor = load_ptr(owner, _DESCRIPTOR)
    words: i64 = load_i64(descriptor, _WORDS)
    stride: i64 = load_i64(descriptor, _STRIDE)
    total: i64 = words * load_i64(owner, _ELEMENTS)
    examined: i64 = 0
    cell = stack_alloc(8)
    while cursor < total and examined < limit:
        word: i64 = cursor % words
        mask: i64 = load_i64(descriptor, _MASK + (word // 64) * 8)
        if (logical_shift_right_i64(mask, word & 63) & 1) != 0:
            slot = ptr_add(owner, _FIRST + (cursor // words) * stride + word * 8)
            value: i64 = load_i64(slot, 0)
            if value != 0:
                found = pcc_rt_deferred_owner(value)
                if ptr_is_null(found) == 0 and ptr_diff(found, owner) != 0:
                    store_ptr(cell, 0, found)
                    call_void_ptr_i64_ptr(visitor, cell, 1, context)
                    if ptr_is_null(load_ptr(cell, 0)) != 0:
                        store_ptr(slot, 0, null())
        cursor = cursor + 1
        examined = examined + 1
    store_i64(state_out, 0, -1)
    if cursor < total:
        store_i64(state_out, 0, cursor)
    store_i64(state_out, 8, examined)
    return 1
