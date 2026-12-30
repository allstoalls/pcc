"""GC pages of the object slabs: generation, flags, live bytes, mark bits.

An object slab that holds a registered cell has a record array
(freestanding_allocator.pcc_allocator_object_node_record_ensure). The same
mapping, after the records, holds the slab's GC page: a header and two mark
bitmaps of one bit per cell. Marking alternates between the two bitmaps
(pcc_gc_page_mark_epoch): a mark begins by switching to the other one and
clearing it (a few words per slab, pcc_gc_page_marks_begin), sets bits in
it, and its verdict reads it; the bitmap left behind keeps the previous
finished mark for page selection.

The page header:
- PAGE_GENERATION: 0 young, 1 old (GC4 ages slabs; GC1-GC3 slabs stay 0).
- PAGE_FLAGS: PAGE_FLAG_EVACUATING while GC4 evacuates the slab, so no copy
  target is taken from it.
- PAGE_LIVE_BYTES: the bytes of the slab's marked cells when its last mark
  finished, the density GC4 selects pages by.

Objects outside object slabs (raw, large and static storage) have no page
and keep their colour in the object header; every primitive answers -1 for
them so the caller takes that path.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i64,
    atomic_store_i64,
    global_addr,
    is_tagged_int,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_is_null,
    ptr_to_int,
    store_i64,
)


__pcc_freestanding__ = True


PAGE_GENERATION = 0
PAGE_FLAGS = 8
PAGE_LIVE_BYTES = 16
PAGE_FLAG_EVACUATING = 1
# The allocator's GC_PAGE_HEADER_BYTES and OBJECT_NODE_RECORD_BYTES.
GC_PAGE_HEADER_BYTES = 64
OBJECT_NODE_RECORD_BYTES = 96
# A record node's span (freestanding_gc_object_nodes NODE_RECORD_SPAN) and
# the span's record array (SPAN_NODE_RECORDS): record ``cell`` of the array
# is the node of the span's cell ``cell``.
NODE_RECORD_SPAN = 24
SPAN_NODE_RECORDS = 48



