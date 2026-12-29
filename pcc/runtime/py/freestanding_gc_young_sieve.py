"""Which young objects a collection has to judge at all.

Most young collections find no garbage, and the exact verdict of
``freestanding_gc_backend0_collector.py`` costs a node, two walks over the
slots and two lookups for each reference before it can say so. The sieve asks
the same question with one word for each object, in the stopped world:

1. gather: each object of the young view gets its reference count in the word
   of its cell that holds the requested size, which nobody reads in the stop;
2. subtract: each reference that one of them holds to another takes one away,
   so an object keeps the number of its references from outside the view;
3. rescue: what an object with outside references refers to has a referrer
   that stays, and so on. It ends when no object without them is left;
4. the size words are put back. Only objects that nothing rescued get a node,
   and the exact verdict decides about them.

The verdict is safe for any set of nodes, so nothing is freed because of the
sieve. It also misses no garbage: everything that refers to an unreachable
object is unreachable too, so no such object is rescued.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)

__pcc_freestanding__ = True

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_visit_object_readonly_edges = extern("pcc_gc_visit_object_readonly_edges", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_granule_is_object_start = extern(
    "pcc_gc_granule_is_object_start", (c_ptr,), c_int64
)
pcc_gc_managed_pointer_index_contains = extern(
    "pcc_gc_managed_pointer_index_contains", (c_ptr,), c_int64
)
pcc_gc_materialize_one = extern("pcc_gc_materialize_one", (c_ptr,), c_int64)
pcc_gc_middle_note = extern("pcc_gc_middle_note", (c_ptr,), c_void)
pcc_gc_middle_drop = extern("pcc_gc_middle_drop", (), c_void)

# The young log's chunks and the blocks of the middle generation, as
# freestanding_gc_tracking.py lays them out: the first word names the next one.
_CHUNK_USED: i64 = 8
_CHUNK_ITEMS: i64 = 48
_BLOCK_COUNT: i64 = 8
_BLOCK_ITEMS: i64 = 16

_TRACKED: i64 = 2

# The requested size of a cell, GRANULE_REQUESTED_SIZE_OFFSET.
_SIZE_WORD: i64 = -24

# While the sieve looks at an object its size word is _NONE plus the number of
# its references from outside, at most _MANY of them, or _SAVED once it is
# rescued. A size is never negative, and these words are.
_NONE: i64 = -4611686018427387904
_MANY: i64 = 4294967296
_SAVED: i64 = -4611686009837453312

# One object of the view: its address and the size that belongs to it.
_ITEM_BYTES: i64 = 16

# The visitors' context.
_LEFT: i64 = 0          # objects without a reference from outside
_YOUNG: i64 = 8         # the flag that each object of the view carries
_STACK: i64 = 16        # rescued objects that are still to look into
_STACKED: i64 = 24
_COUNT: i64 = 32         # objects of the view
_CONTEXT_BYTES: i64 = 48

_NOT_SIEVED: i64 = -2


@c_abi_export("pcc_gc_sieve_subtract_slot")
def _subtract_slot(slot, role: i64, context) -> None:
    if role == 3:  # borrowed update-only metadata is not a graph edge
        return
    _subtract_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_sieve_subtract_value")
def _subtract_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    if (load_i32(child, 12) & load_i64(context, _YOUNG)) == 0:
        return
    word: i64 = load_i64(child, _SIZE_WORD)
    if word >= 0:
        return
    store_i64(child, _SIZE_WORD, word - 1)
    if word == _NONE + 1:
        store_i64(context, _LEFT, load_i64(context, _LEFT) + 1)


@c_abi_export("pcc_gc_sieve_rescue_slot")
def _rescue_slot(slot, role: i64, context) -> None:
    if role == 3:
        return
    _rescue_value(pcc_gc_load_ptr(null(), slot), context)


@c_abi_export("pcc_gc_sieve_rescue_value")
def _rescue_value(child, context) -> None:
    if ptr_is_null(child) != 0 or is_tagged_int(child) != 0:
        return
    if (load_i32(child, 12) & load_i64(context, _YOUNG)) == 0:
        return
    word: i64 = load_i64(child, _SIZE_WORD)
    if word > _NONE:
        return
    store_i64(child, _SIZE_WORD, _SAVED)
    store_i64(context, _LEFT, load_i64(context, _LEFT) - 1)
    stacked: i64 = load_i64(context, _STACKED)
    store_ptr(load_ptr(context, _STACK), stacked * 8, child)
    store_i64(context, _STACKED, stacked + 1)


@c_abi_export("pcc_gc_sieve_restore")
def _restore(items, count: i64) -> None:
    index: i64 = 0
    while index < count:
        item = ptr_add(items, index * _ITEM_BYTES)
        store_i64(load_ptr(item, 0), _SIZE_WORD, load_i64(item, 8))
        index = index + 1


@c_abi_export("pcc_gc_sieve_gather")
def _gather(addresses, used: i64, rejoin: i64, items, context) -> i64:
    """Add the objects that a list of addresses names to the view, or return 0
    when one of them does not live in a cell. A logged object still has to be
    tracked and young; one of the middle generation (``rejoin``) has to be
    tracked, and becomes young again."""
    young: i64 = load_i64(context, _YOUNG)
    count: i64 = load_i64(context, _COUNT)
    index: i64 = 0
    while index < used:
        obj = load_ptr(addresses, index * 8)
        index = index + 1
        if pcc_gc_granule_is_object_start(obj) != 1:
            if pcc_gc_managed_pointer_index_contains(obj) != 0:
                store_i64(context, _COUNT, count)
                return 0
            continue
        flags: i64 = load_i32(obj, 12)
        if (flags & _TRACKED) == 0 or (rejoin == 0 and (flags & young) == 0):
            continue
        size: i64 = load_i64(obj, _SIZE_WORD)
        if size < 0:
            # Named twice.
            continue
        if rejoin != 0:
            store_i32(obj, 12, flags | young)
        item = ptr_add(items, count * _ITEM_BYTES)
        store_ptr(item, 0, obj)
        store_i64(item, 8, size)
        references: i64 = load_i64(obj, 0)
        if references <= 0 or references > _MANY:
            # A count of zero belongs to a release that stopped before its
            # untrack: its fields still own references.
            references = _MANY
        store_i64(obj, _SIZE_WORD, _NONE + references)
        count = count + 1
    store_i64(context, _COUNT, count)
    return 1


@c_abi_export("pcc_gc_sieve_subtract")
def _subtract(items, count: i64, context) -> None:
    visitor = function_addr("pcc_gc_sieve_subtract_slot")
    value_visitor = function_addr("pcc_gc_sieve_subtract_value")
    index: i64 = 0
    while index < count:
        pcc_gc_visit_object_readonly_edges(load_ptr(items, index * _ITEM_BYTES), visitor, value_visitor, context)
        index = index + 1


@c_abi_export("pcc_gc_sieve_rescue")
def _rescue(items, count: i64, context) -> None:
    """Rescue what the objects with references from outside refer to, until no
    object is left without them or nothing refers to those that are."""
    visitor = function_addr("pcc_gc_sieve_rescue_slot")
    value_visitor = function_addr("pcc_gc_sieve_rescue_value")
    index: i64 = 0
    while index < count and load_i64(context, _LEFT) > 0:
        obj = load_ptr(items, index * _ITEM_BYTES)
        outside: i64 = load_i64(obj, _SIZE_WORD) - _NONE
        if outside > 0 and outside <= _MANY:
            pcc_gc_visit_object_readonly_edges(obj, visitor, value_visitor, context)
            stacked: i64 = load_i64(context, _STACKED)
            while stacked > 0:
                store_i64(context, _STACKED, stacked - 1)
                pcc_gc_visit_object_readonly_edges(
                    load_ptr(load_ptr(context, _STACK), (stacked - 1) * 8), visitor, value_visitor, context
                )
                stacked = load_i64(context, _STACKED)
        index = index + 1


@c_abi_export("pcc_gc_sieve_view")
def _view(items, count: i64, left: i64, stack) -> i64:
    """Put the sizes back, and give nodes to the ``left`` objects that nothing
    rescued. Return their number, or -1."""
    if left == 0:
        _restore(items, count)
        return 0
    unsaved: i64 = 0
    index: i64 = 0
    while index < count:
        item = ptr_add(items, index * _ITEM_BYTES)
        obj = load_ptr(item, 0)
        if load_i64(obj, _SIZE_WORD) <= _NONE:
            store_ptr(stack, unsaved * 8, obj)
            unsaved = unsaved + 1
            store_ptr(item, 0, null())
        store_i64(obj, _SIZE_WORD, load_i64(item, 8))
        index = index + 1
    index = 0
    while index < unsaved:
        if pcc_gc_materialize_one(load_ptr(stack, index * 8)) < 0:
            return -1
        index = index + 1
    return unsaved


@c_abi_export("pcc_gc_sieve_keep")
def _keep(items, count: i64, young: i64, middle: i64) -> None:
    """The others have been looked at: they are no longer young."""
    index: i64 = 0
    while index < count:
        obj = load_ptr(items, index * _ITEM_BYTES)
        if ptr_is_null(obj) == 0:
            store_i32(obj, 12, load_i32(obj, 12) & ~young)
            if middle != 0:
                pcc_gc_middle_note(obj)
        index = index + 1


@c_abi_export("pcc_gc_sieve_named")
def _named(list_, count_offset: i64) -> i64:
    """How many addresses a chain of chunks or blocks has."""
    total: i64 = 0
    while ptr_is_null(list_) == 0:
        total = total + load_i64(list_, count_offset)
        list_ = load_ptr(list_, 0)
    return total


@c_abi_export("pcc_gc_young_sieve")
def pcc_gc_young_sieve(rejoin: i64, middle: i64) -> i64:
    """Stopped world, a complete young log and no part of a full collection's
    candidates: build the view of a young collection from the objects that may
    be garbage. ``rejoin`` adds the middle generation to those it looks at;
    ``middle`` puts the ones it keeps there. Return the number of nodes, -1
    when one could not be made, or _NOT_SIEVED without a change when the whole
    view has to be judged."""
    chunks = int_to_ptr(atomic_load_i64(global_addr("pcc_gc_young_log_chunks"), 0, "acquire"))
    blocks = null()
    if rejoin != 0:
        blocks = global_load_ptr("pcc_gc_middle_blocks")
    capacity: i64 = _named(chunks, _CHUNK_USED) + _named(blocks, _BLOCK_COUNT)
    if capacity == 0:
        return 0
    items = malloc(capacity * (_ITEM_BYTES + 8))
    if ptr_is_null(items) != 0:
        return _NOT_SIEVED
    context = stack_alloc(_CONTEXT_BYTES)
    young: i64 = atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire")
    store_i64(context, _YOUNG, young)
    store_i64(context, _LEFT, 0)
    store_i64(context, _COUNT, 0)
    store_i64(context, _STACKED, 0)
    stack = ptr_add(items, capacity * _ITEM_BYTES)
    store_ptr(context, _STACK, stack)
    in_cells: i64 = 1
    while in_cells != 0 and ptr_is_null(chunks) == 0:
        in_cells = _gather(ptr_add(chunks, _CHUNK_ITEMS), load_i64(chunks, _CHUNK_USED), 0, items, context)
        chunks = load_ptr(chunks, 0)
    while in_cells != 0 and ptr_is_null(blocks) == 0:
        in_cells = _gather(ptr_add(blocks, _BLOCK_ITEMS), load_i64(blocks, _BLOCK_COUNT), 1, items, context)
        blocks = load_ptr(blocks, 0)
    count: i64 = load_i64(context, _COUNT)
    if in_cells == 0:
        _restore(items, count)
        free(items)
        return _NOT_SIEVED
    _subtract(items, count, context)
    _rescue(items, count, context)
    nodes: i64 = _view(items, count, load_i64(context, _LEFT), stack)
    if nodes >= 0:
        if rejoin != 0:
            pcc_gc_middle_drop()
        _keep(items, count, young, middle)
    free(items)
    return nodes
