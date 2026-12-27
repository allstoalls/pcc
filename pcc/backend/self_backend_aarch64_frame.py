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
from .self_backend_value_arena import CompilerIntArena

if sys.implementation.name == "cpython":
    from dataclasses import replace
    from .self_backend_ir import ParsedFunction
    from .self_backend_kernel import IndexedFunctionKernel


@dataclass
class PhysicalFrameLayout:
    original_size: int
    original_slots: list[int]
    original_allocas: list[tuple[int, int]]
    original_reloads: list[int]
    padding: list[tuple[int, int]]
    moved: bool
    _owned_physical_remaps: list[tuple[int, int, int]] | None = None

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
    stackmap plan unless the private remap is proven equivalent;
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
            keep(offset, layout.third, kernel.alloca_alignment(value_id, max(layout.fourth, 8)))
        slot_id = kernel.value_slot_id(value_id)
        if slot_id >= 0 and _value_needs_slot(func, kernel, value_id):
            layout = kernel.type_layout(kernel.slot_type_id(slot_id))
            keep(old_slots[slot_id], layout.first, layout.second)
    if kernel.hidden_sret_slot_id >= 0:
        keep(old_slots[kernel.hidden_sret_slot_id], 8, 8)

    # Safepoints repeat the same few root cells; one span each is enough.
    cells: set[int] = set()

    def keep_cell(offset: int) -> None:
        if offset not in cells:
            cells.add(offset)
            keep(offset, 8, 8)

    packed = plan.packed_records
    if packed is not None:
        for index in range(len(packed.location_scalars) // 2):
            location = packed.location_scalars.get2_unchecked(index)
            keep_cell(-location.first)
        for index in range(len(packed.reload_scalars) // 3):
            reload = packed.reload_scalars.get3_unchecked(index)
            keep_cell(-reload.first)
            keep_cell(-reload.second)
    else:
        for record in plan.records:
            for location in record.locations:
                keep_cell(-location.offset)
            for reload in record.reloads:
                keep_cell(-reload.source_offset)
                keep_cell(-reload.destination_offset)

    # Positive distances from FP: [low, high) is one physical storage span.
    # Merge overlaps, not adjacency, so independent objects can be repacked.
    spans.sort()
    groups: list[tuple[int, int, int]] = []
    group_low = 0
    group_high = 0
    group_alignment = 0
    for low, high, alignment in spans:
        if group_alignment and low < group_high:
            if high > group_high:
                group_high = high
            if alignment > group_alignment:
                group_alignment = alignment
            continue
        if group_alignment:
            groups.append((group_low, group_high, group_alignment))
        group_low = low
        group_high = high
        group_alignment = alignment
    if group_alignment:
        groups.append((group_low, group_high, group_alignment))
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
    if _capture_remaps:
        result._owned_physical_remaps = remaps
    return result


def try_remap_owned_stack_map_plan(func, plan, layout):
    """Leave the original plan intact on an unproven layout or memory refusal."""
    try:
        return _try_remap_owned_stack_map_plan(func, plan, layout)
    except MemoryError:
        return None


def _try_remap_owned_stack_map_plan(func, plan, layout):
    """Translate a freshly built private plan before consuming its kernel.

    Compaction keeps every addressable alloca, root and reload endpoint.
    Disjoint intervals retain their order and each moves as a unit. Thus a
    bijection on the kept cells preserves the dataflow facts and route IDs.
    Only physical offsets and the frame size change. Return None to request
    a full rebuild for any other plan or an unproven translation.
    """
    from .self_backend_precise_stackmaps import FunctionStackMapPlan, PackedPlannedSafepoints

    if sys.implementation.name == "cpython":
        if (type(func) is not ParsedFunction or type(plan) is not FunctionStackMapPlan
                or type(layout) is not PhysicalFrameLayout
                or type(plan.packed_records) is not PackedPlannedSafepoints
                or type(get_indexed_function_kernel(func)) is not IndexedFunctionKernel):
            return None
    packed = plan.packed_records
    remaps = layout._owned_physical_remaps
    if (not layout.moved or remaps is None or packed is None or func.blocks
            or not func.indexed_slot_projection or plan.target != "aarch64-darwin"
            or plan.frame_size != layout.original_size or plan.function_name != func.name
            or func.frame_size < 0 or func.frame_size % 16
            or packed.block_names is not get_indexed_function_kernel(func).block_names
            or plan.records or plan.block_entry_labels or plan.instruction_suffix_labels
            or plan.terminator_prefix_labels or packed.location_group_keys
            or packed.location_identity_index or packed.location_content_index):
        return None
    locations = packed.location_scalars
    reloads = packed.reload_scalars
    if sys.implementation.name == "cpython":
        if type(remaps) is not list:
            return None
        for arena in (locations, reloads):
            if (type(arena) is not CompilerIntArena or arena._closed or arena._address != 0
                    or type(arena._values) is not list or arena._length != len(arena._values)):
                return None
    if len(locations) % 2 or len(reloads) % 3:
        return None

    old_end = 0
    new_end = 0
    for row in remaps:
        if sys.implementation.name == "cpython":
            if type(row) is not tuple or len(row) != 3 or any(type(v) is not int for v in row):
                return None
        low, high, shift = row
        if (not old_end <= low < high <= layout.original_size
                or not new_end <= low - shift < high - shift <= func.frame_size):
            return None
        old_end = high
        new_end = high - shift

    def interval(old: int) -> int:
        first = 0
        last = len(remaps)
        while first < last:
            middle = (first + last) // 2
            if remaps[middle][1] < old:
                first = middle + 1
            else:
                last = middle
        if first < len(remaps) and remaps[first][0] < old:
            return first
        return -1

    # An alloca can contain interior roots even when no safepoint was
    # emitted for a particular state. Require the whole object to move together.
    kernel = get_indexed_function_kernel(func)
    for value_id, old in layout.original_allocas:
        span = kernel.type_span(kernel.alloca_type_id(value_id))
        width = span.third
        new_offset = kernel.alloca_offset(value_id)
        if width < 0 or new_offset < 0:
            return None
        if width:
            index = interval(old)
            if (index < 0 or old - width < remaps[index][0] or remaps[index][2] % 8
                    or new_offset != old - remaps[index][2]):
                return None

    offsets = {}

    def translate(negative: int) -> int:
        if type(negative) is not int or negative >= 0 or negative % 8:
            return 0
        cached = offsets.get(negative, 0)
        if cached:
            return cached
        index = interval(-negative)
        if index < 0:
            return 0
        start, _, delta = remaps[index]
        if -negative - 8 < start or delta % 8:
            return 0
        offsets[negative] = negative + delta
        return negative + delta

    if sys.implementation.name == "cpython":
        # Host arenas use lists. Keep the validated host storage and avoid
        # per-element arena dispatch when staging its private replacement.
        mapped_locations = locations._values.copy()
        mapped_reloads = reloads._values.copy()
        for i in range(0, len(mapped_locations), 2):
            root = translate(mapped_locations[i])
            kind = mapped_locations[i + 1]
            if not root or type(kind) is not int or kind not in (0, 1):
                return None
            mapped_locations[i] = root
        for j in range(0, len(mapped_reloads), 3):
            source = translate(mapped_reloads[j])
            destination = translate(mapped_reloads[j + 1])
            if not source or not destination or type(mapped_reloads[j + 2]) is not int:
                return None
            mapped_reloads[j] = source
            mapped_reloads[j + 1] = destination
        replacement = replace(plan, frame_size=func.frame_size)
        locations._values = mapped_locations
        reloads._values = mapped_reloads
        return replacement

    # Keep the old owners intact until both lanes and their plan are ready.
    new_locations = CompilerIntArena(len(locations))
    new_reloads = None
    try:
        new_reloads = CompilerIntArena(len(reloads))
        for i in range(0, len(locations), 2):
            root = translate(locations.get_unchecked(i))
            kind = locations.get_unchecked(i + 1)
            if not root or kind not in (0, 1):
                return None
            new_locations.append2(root, kind)
        for j in range(0, len(reloads), 3):
            source = translate(reloads.get_unchecked(j))
            destination = translate(reloads.get_unchecked(j + 1))
            if not source or not destination:
                return None
            new_reloads.append3(source, destination, reloads.get_unchecked(j + 2))
        replacement = FunctionStackMapPlan(
            plan.function_name, plan.function_id, func.frame_size, plan.end_label,
            (), (), (), (), plan.target, packed,
        )
        packed.location_scalars = new_locations
        packed.reload_scalars = new_reloads
    finally:
        if packed.location_scalars is not new_locations:
            new_locations.close()
        if new_reloads is not None and packed.reload_scalars is not new_reloads:
            new_reloads.close()
    locations.close()
    reloads.close()
    return replacement


if sys.implementation.name == "cpython":
    from .self_backend_aarch64_host_flat_sequence import register_flat_methods
    register_flat_methods(sys.modules[__name__], (
        "compact_aarch64_frame", "try_remap_owned_stack_map_plan",
        "_try_remap_owned_stack_map_plan",
    ))
    register_flat_methods(PhysicalFrameLayout, ("restore",))
