"""Finalize physical AArch64 slots after register allocation.

The target-neutral slots are candidates, not all physical storage. Keep the
whole addressable objects and every root/reload cell, then pack the spans still
used by the final scalar emitter. Slot identities and types do not change.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

from . import BackendUnavailable
from .self_backend_aarch64_darwin_regalloc import _value_needs_slot
from .self_backend_ir import (
    AllocaInfo,
    SlotInfo,
    _align_to,
    parsed_function_publish_alloca_slot,
    parsed_function_publish_value_slot,
)
from .self_backend_kernel import get_indexed_function_kernel


@dataclass
class PhysicalFrameLayout:
    original_size: int
    original_slots: list[int]
    original_allocas: list[tuple[int, int]]
    original_reloads: list[int]
    padding: list[tuple[int, int]]
    moved: bool

    def restore(self, func) -> None:
        """A reused prepared module retains its target-neutral input layout."""
        kernel = get_indexed_function_kernel(func)
        for slot_id, offset in enumerate(self.original_slots):
            kernel.slot_scalars.set_unchecked(slot_id * 2, offset)
        for value_id, offset in self.original_allocas:
            kernel.value_scalars.set_unchecked(value_id * 8 + 3, offset)
        func.frame_size = self.original_size
        func.aarch64_reload_slot_offsets = self.original_reloads
        _refresh_legacy_slots(func, kernel)


def _refresh_legacy_slots(func, kernel) -> None:
    if func.indexed_slot_projection:
        return
    for value_id, name in enumerate(kernel.value_names):
        slot_id = kernel.value_slot_id(value_id)
        if slot_id >= 0:
            parsed_function_publish_value_slot(func, name, SlotInfo(
                kernel.slot_offset(slot_id),
                kernel.type_desc(kernel.slot_type_id(slot_id)),
            ))
        offset = kernel.alloca_offset(value_id)
        if offset >= 0:
            parsed_function_publish_alloca_slot(func, name, AllocaInfo(
                offset, kernel.type_desc(kernel.alloca_type_id(value_id)),
            ))
    if kernel.hidden_sret_slot_id >= 0:
        slot_id = kernel.hidden_sret_slot_id
        func.hidden_sret_slot = SlotInfo(
            kernel.slot_offset(slot_id), kernel.type_desc(kernel.slot_type_id(slot_id)),
        )


def compact_aarch64_frame(func, plan, *, _capture_remaps: bool = False) -> PhysicalFrameLayout:
    """Remap the final physical layout, retaining unmaterialized slot IDs.

    Unused scalar slots keep their nominal offsets just as in the existing
    frameless proof: no emitted access may use them. Any shared slot needed by
    one value remains physical for all aliases. The caller must rebuild the
    stackmap plan unless the private host remap is proven equivalent;
    do not rerun register allocation.
    """
    kernel = get_indexed_function_kernel(func)
    slot_count = len(kernel.slot_scalars) // 2
    old_slots = [kernel.slot_offset(index) for index in range(slot_count)]
    old_allocas = []
    spans: list[tuple[int, int, int]] = []

    def keep(offset: int, size: int, alignment: int) -> None:
        if size == 0:
            return
        if offset < size or offset > func.frame_size or alignment <= 0:
            raise BackendUnavailable("invalid physical frame span")
        spans.append((offset - size, offset, alignment))

    for value_id in range(len(kernel.value_names)):
        offset = kernel.alloca_offset(value_id)
        if offset >= 0:
            old_allocas.append((value_id, offset))
            layout = kernel.type_span(kernel.alloca_type_id(value_id))
            keep(offset, layout.third, max(layout.fourth, 8))
        slot_id = kernel.value_slot_id(value_id)
        if slot_id >= 0 and _value_needs_slot(func, kernel, value_id):
            layout = kernel.type_layout(kernel.slot_type_id(slot_id))
            keep(old_slots[slot_id], layout.first, layout.second)
    if kernel.hidden_sret_slot_id >= 0:
        keep(old_slots[kernel.hidden_sret_slot_id], 8, 8)

    packed = plan.packed_records
    if packed is not None:
        for index in range(len(packed.location_scalars) // 2):
            location = packed.location_scalars.get2_unchecked(index)
            keep(-location.first, 8, 8)
        for index in range(len(packed.reload_scalars) // 3):
            reload = packed.reload_scalars.get3_unchecked(index)
            keep(-reload.first, 8, 8)
            keep(-reload.second, 8, 8)
    else:
        for record in plan.records:
            for location in record.locations:
                keep(-location.offset, 8, 8)
            for reload in record.reloads:
                keep(-reload.source_offset, 8, 8)
                keep(-reload.destination_offset, 8, 8)

    # Positive distances from FP: [low, high) is one physical storage span.
    # Merge overlaps, not adjacency, so independent objects can be repacked.
    spans.sort()
    groups: list[tuple[int, int, int]] = []
    for low, high, alignment in spans:
        if groups and low < groups[-1][1]:
            previous = groups[-1]
            groups[-1] = (previous[0], max(high, previous[1]),
                          max(alignment, previous[2]))
        else:
            groups.append((low, high, alignment))
    remaps: list[tuple[int, int, int]] = []
    padding: list[tuple[int, int]] = []
    cursor = 0
    for low, high, alignment in groups:
        width = high - low
        residue = high % alignment
        new_high = _align_to(cursor + width - residue, alignment) + residue
        new_low = new_high - width
        if new_low > cursor:
            padding.append((cursor, new_low))
        remaps.append((low, high, high - new_high))
        cursor = new_high
    new_size = _align_to(cursor, 16)
    if new_size > cursor:
        padding.append((cursor, new_size))

    def remap(offset: int) -> int:
        low_index = 0
        high_index = len(remaps)
        while low_index < high_index:
            middle = (low_index + high_index) // 2
            if remaps[middle][1] < offset:
                low_index = middle + 1
            else:
                high_index = middle
        if low_index < len(remaps):
            low, high, shift = remaps[low_index]
            if low < offset <= high:
                return offset - shift
        return offset

    result = PhysicalFrameLayout(
        func.frame_size, old_slots, old_allocas,
        list(func.aarch64_reload_slot_offsets), padding, new_size != func.frame_size,
    )
    for slot_id, offset in enumerate(old_slots):
        new_offset = remap(offset)
        kernel.slot_scalars.set_unchecked(slot_id * 2, new_offset)
        result.moved = result.moved or new_offset != offset
    for value_id, offset in old_allocas:
        new_offset = remap(offset)
        kernel.value_scalars.set_unchecked(value_id * 8 + 3, new_offset)
        result.moved = result.moved or new_offset != offset
    func.frame_size = new_size
    _refresh_legacy_slots(func, kernel)
    if sys.implementation.name == "cpython":
        if _capture_remaps:
            result._owned_physical_remaps = remaps
    return result


if sys.implementation.name == "cpython":
    from bisect import bisect_left
    from dataclasses import replace
    from .self_backend_value_arena import CompilerIntArena
    from .self_backend_kernel import IndexedFunctionKernel
    from .self_backend_ir import ParsedFunction

    def try_remap_owned_stack_map_plan(func, plan, layout):
        # No partial publication on an allocation failure anywhere in the
        # proof. The original rebuild owns the fallback error semantics.
        try:
            return _try_remap_owned_stack_map_plan(func, plan, layout)
        except MemoryError:
            return None

    def _try_remap_owned_stack_map_plan(func, plan, layout):
        """Reuse a private canonical plan after monotonic physical compaction.

        Whole addressable allocas and all prior physical root/reload cells are
        kept by compact_aarch64_frame. The strictly order-preserving,
        injective translation preserves location equality, root provenance,
        reload deduplication/order, and every logical state/route/ordinal.
        Validate the exact geometry and all materialized lane values before
        publishing either new lane owner. The public path never calls here.
        """
        from .self_backend_precise_stackmaps import FunctionStackMapPlan, PackedPlannedSafepoints
        if (type(func) is not ParsedFunction or func.blocks
                or not func.indexed_slot_projection or type(plan) is not FunctionStackMapPlan
                or type(layout) is not PhysicalFrameLayout
                or plan.target != "aarch64-darwin" or plan.frame_size != layout.original_size
                or plan.function_name != func.name):
            return None
        packed = plan.packed_records
        kernel = get_indexed_function_kernel(func)
        if (type(packed) is not PackedPlannedSafepoints
                or type(kernel) is not IndexedFunctionKernel
                or packed.block_names is not kernel.block_names
                or plan.records or plan.block_entry_labels or plan.instruction_suffix_labels
                or plan.terminator_prefix_labels or packed.location_group_keys
                or packed.location_identity_index or packed.location_content_index):
            return None
        loc, reload = packed.location_scalars, packed.reload_scalars
        for a, width in ((loc, 2), (reload, 3)):
            if (type(a) is not CompilerIntArena or a._address != 0 or a._closed
                    or type(a._values) is not list or a._length != len(a._values)
                    or a._length % width):
                return None
        remaps = getattr(layout, "_owned_physical_remaps", None)
        if type(remaps) is not list or not layout.moved or func.frame_size < 0 or func.frame_size % 16:
            return None
        # Physical spans are disjoint, sorted, shift by a constant within
        # each interval, and remain disjoint in the same order after packing.
        highs = []
        old_end = 0
        new_end = 0
        for row in remaps:
            if type(row) is not tuple or len(row) != 3 or any(type(v) is not int for v in row):
                return None
            lo, hi, shift = row
            if not (old_end <= lo < hi <= layout.original_size
                    and new_end <= lo-shift < hi-shift <= func.frame_size):
                return None
            highs.append(hi)
            old_end = hi
            new_end = hi-shift
        def interval(offset):
            i=bisect_left(highs,offset)
            if i < len(remaps):
                lo,hi,shift=remaps[i]
                if lo < offset <= hi:
                    return i
            return -1
        # Every full old alloca remains one translated interval (not merely
        # the materialized root rows). This covers root states never emitted,
        # aliases that enter/leave and all root provenance before liveness.
        for value_id, old in layout.original_allocas:
            width = kernel.type_span(kernel.alloca_type_id(value_id)).third
            new = kernel.alloca_offset(value_id)
            if width < 0 or new < 0:
                return None
            if width:
                i=interval(old)
                if (i < 0 or interval(old-width+1)!=i
                        or remaps[i][2] % 8 or new!=old-remaps[i][2]):
                    return None
        cache={}
        def translate(negative):
            if type(negative) is not int or negative >= 0 or negative % 8:
                return None
            old=-negative
            prior=cache.get(old)
            if prior is not None:
                return prior
            i=interval(old)
            if i < 0:
                return None
            new=old-remaps[i][2]
            if new<=0 or new>func.frame_size or new%8:
                return None
            result=-new
            cache[old]=result
            return result
        # The old packed owners remain unchanged until both full lanes and
        # the replacement frozen plan have been prepared. Memory refusal is
        # merely a declined optimization, not a partially remapped plan.
        try:
            locations=loc._values.copy()
            reloads=reload._values.copy()
            for i in range(0,len(locations),2):
                v=translate(locations[i])
                if v is None or type(locations[i+1]) is not int or locations[i+1] not in (0,1):
                    return None
                locations[i]=v
            for i in range(0,len(reloads),3):
                source=translate(reloads[i])
                dest=translate(reloads[i+1])
                if source is None or dest is None or type(reloads[i+2]) is not int:
                    return None
                reloads[i]=source
                reloads[i+1]=dest
            replacement=replace(plan,frame_size=func.frame_size)
        except MemoryError:
            return None
        loc._values=locations
        reload._values=reloads
        return replacement


    from .self_backend_aarch64_host_flat_sequence import register_flat_methods
    register_flat_methods(sys.modules[__name__], (
        "compact_aarch64_frame", "try_remap_owned_stack_map_plan",
        "_try_remap_owned_stack_map_plan",
    ))
    register_flat_methods(PhysicalFrameLayout, ("restore",))
