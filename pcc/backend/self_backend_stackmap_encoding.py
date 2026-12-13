"""Final stack-map encoding shared by compiler emitters and the x86 assembler.

The assembler receives completed plans. It must not import IR analysis or
the target selectors to encode their scalar fields.
"""

from __future__ import annotations

from pcc.extern import c_int64, c_ptr, extern, c_obj
from pcc.unsafe import (
    free,
    malloc,
    memset,
    ptr_is_null,
    store_i8,
    store_i32,
    store_i64,
)

from . import BackendUnavailable
from .precise_stackmap import (
    ARCH_X86_64, LOCATION_MANAGED, LOCATION_OWNED, LOCATION_STACK_INDIRECT,
    MAGIC, NO_BASE, NO_OFFSET, POINTER_SIZE, PreciseStackMapError,
    SAFEPOINT_CALL, SAFEPOINT_LOOP, VERSION, _check_uint,
    _FUNCTION as _STACK_MAP_FUNCTION_CODEC,
    _HEADER as _STACK_MAP_HEADER_CODEC,
    _LOCATION as _STACK_MAP_LOCATION_CODEC,
    _RECORD as _STACK_MAP_RECORD_CODEC,
)
from .self_backend_value_arena import CompilerIntArena

_STACK_MAP_RECORD_SCALAR_COUNT = 10
_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)


# Entry records stay: a walk never meets one (its pc is no return address),
# and every function has exactly one.
_ROOTLESS_PRUNABLE_KINDS = (SAFEPOINT_LOOP, SAFEPOINT_CALL)


def _planned_record_is_rootless(record) -> bool:
    """A call or loop safepoint with no managed location, flag or exception
    edge: its frame has nothing to root at that pc, and a stack walk that
    finds no record at a return address skips the frame, so the table omits it
    (stack-map step 2). The code and its labels are unchanged."""
    return (
        record.kind in _ROOTLESS_PRUNABLE_KINDS
        and record.flags == 0
        and not record.exceptional_block
        and not record.locations
    )


def _pack_stack_map_record_arena(records: CompilerIntArena) -> bytes:
    """Pack final stack-map records without one bytes object per row."""

    if len(records) % _STACK_MAP_RECORD_SCALAR_COUNT:
        raise BackendUnavailable("stack-map record scalar count is malformed")
    record_count = len(records) // _STACK_MAP_RECORD_SCALAR_COUNT
    if not records.uses_native_storage:
        chunks: list[bytes] = []
        record_index = 0
        while record_index < record_count:
            offset = record_index * _STACK_MAP_RECORD_SCALAR_COUNT
            chunks.append(_STACK_MAP_RECORD_CODEC.pack(
                records.get_unchecked(offset),
                records.get_unchecked(offset + 1),
                records.get_unchecked(offset + 2),
                records.get_unchecked(offset + 3),
                records.get_unchecked(offset + 4),
                records.get_unchecked(offset + 5),
                records.get_unchecked(offset + 6),
                records.get_unchecked(offset + 7),
                records.get_unchecked(offset + 8),
                records.get_unchecked(offset + 9),
            ))
            record_index += 1
        return b"".join(chunks)

    total = record_count * _STACK_MAP_RECORD_CODEC.size
    if total == 0:
        return b""
    allocation = malloc(total)
    if ptr_is_null(allocation):
        raise MemoryError("stack-map record pack allocation failed")
    memset(allocation, 0, total)
    record_index = 0
    while record_index < record_count:
        source = record_index * _STACK_MAP_RECORD_SCALAR_COUNT
        destination = record_index * _STACK_MAP_RECORD_CODEC.size
        store_i64(allocation, destination, records.get_unchecked(source))
        store_i32(allocation, destination + 8, records.get_unchecked(source + 1))
        store_i32(allocation, destination + 12, records.get_unchecked(source + 2))
        store_i32(allocation, destination + 16, records.get_unchecked(source + 3))
        store_i32(allocation, destination + 20, records.get_unchecked(source + 4))
        store_i8(allocation, destination + 24, records.get_unchecked(source + 6))
        store_i8(allocation, destination + 25, records.get_unchecked(source + 7))
        store_i32(allocation, destination + 28, records.get_unchecked(source + 9))
        record_index += 1
    result = _py_bytes_new(allocation, total)
    free(allocation)
    if ptr_is_null(result):
        raise MemoryError("stack-map record bytes allocation failed")
    return result


def build_x86_64_stack_map_payload(
    plans: tuple,
    target_offsets: dict[str, int],
    *,
    function_symbol,
    block_label,
) -> tuple[bytes, tuple[tuple[int, str], ...]]:
    """Pack Linux metadata at the owned assembler's final code offsets.

    The text renderer remains the assembly-export/differential oracle.  Object
    emission instead retains the existing plans (which own no IR), resolves
    their labels after variable-length instruction measurement, and publishes
    the same bytes plus named absolute function relocations.  ElfObject owns
    full packed semantic validation before these bytes can be published.
    """

    chunks: list[bytes] = [b""]
    location_chunks: list[bytes] = []
    location_indices: dict[bytes, int] = {}
    # Retain the keyed tuple: a recycled id must never select another root set.
    location_identities: dict[int, tuple] = {}
    relocations: list[tuple[int, str]] = []
    location_count = 0
    payload_size = _STACK_MAP_HEADER_CODEC.size
    ordered_plans = sorted(plans, key=lambda item: item.function_id)
    _check_uint(len(ordered_plans), 32, "function count")
    packed_scalars = CompilerIntArena()
    native_pack = packed_scalars.uses_native_storage
    try:
        for plan in ordered_plans:
            record_chunks: list[bytes] = []
            symbol = function_symbol(plan.function_name)
            start = target_offsets.get(symbol)
            end = target_offsets.get(plan.end_label)
            if start is None or end is None:
                raise BackendUnavailable(
                    "target-final x86 stack-map range missing for " + repr(symbol)
                )
            code_size = end - start
            _check_uint(plan.function_id, 64, "function id", nonzero=True)
            _check_uint(code_size, 32, "function code size", nonzero=True)
            _check_uint(plan.frame_size, 32, "function frame size")
            _check_uint(len(plan.records), 32, "record count")
            records = sorted(
                plan.records,
                key=lambda record: (
                    target_offsets.get(record.label, 1 << 60),
                    record.safepoint_id,
                ),
            )
            # Every record is validated below; rootless ones are not written.
            kept_records = 0
            for kept_record in records:
                if not _planned_record_is_rootless(kept_record):
                    kept_records += 1
            relocations.append((payload_size + 8, symbol))
            chunks.append(_STACK_MAP_FUNCTION_CODEC.pack(
                plan.function_id, 0, code_size, plan.frame_size, kept_records, 0,
            ))
            payload_size += _STACK_MAP_FUNCTION_CODEC.size
            for record in records:
                pc = target_offsets.get(record.label)
                if pc is None:
                    raise BackendUnavailable(
                        "target-final x86 stack-map label missing: "
                        + repr(record.label)
                    )
                instruction_offset = pc - start
                exceptional_offset = NO_OFFSET
                if record.exceptional_block:
                    target = block_label(plan.function_name, record.exceptional_block)
                    exceptional_pc = target_offsets.get(target)
                    if exceptional_pc is None:
                        raise BackendUnavailable(
                            "target-final x86 exception label missing: " + repr(target)
                        )
                    exceptional_offset = exceptional_pc - start
                # Validate before native fixed-width stores: truncation must
                # never turn an invalid plan into a valid wire record.
                _check_uint(record.safepoint_id, 64, "safepoint id", nonzero=True)
                _check_uint(instruction_offset, 32, "instruction offset")
                _check_uint(exceptional_offset, 32, "exceptional offset")
                _check_uint(record.continuation_id, 32, "continuation id")
                _check_uint(len(record.locations), 16, "location count")
                _check_uint(record.kind, 8, "safepoint kind")
                _check_uint(record.flags, 8, "record flags")
                identity = id(record.locations)
                cached = None
                if identity in location_identities:
                    cached = location_identities[identity]
                if cached is not None and cached[0] is record.locations:
                    location_index = cached[1]
                else:
                    parts: list[bytes] = []
                    for location in record.locations:
                        offset = location.offset
                        if (
                            not isinstance(offset, int)
                            or isinstance(offset, bool)
                            or not -(1 << 31) <= offset < (1 << 31)
                        ):
                            raise PreciseStackMapError("location offset is outside int32")
                        parts.append(_STACK_MAP_LOCATION_CODEC.pack(
                            LOCATION_STACK_INDIRECT,
                            LOCATION_MANAGED | (LOCATION_OWNED if location.owned else 0),
                            POINTER_SIZE, 6, NO_BASE, offset, POINTER_SIZE,
                        ))
                    content = b"".join(parts)
                    del parts
                    if content in location_indices:
                        location_index = location_indices[content]
                    else:
                        location_index = location_count
                        location_indices[content] = location_index
                        location_chunks.append(content)
                        location_count += len(record.locations)
                    location_identities[identity] = (record.locations, location_index)
                _check_uint(location_index, 32, "location index")
                if _planned_record_is_rootless(record):
                    continue
                if native_pack:
                    # The arena stores signed i64, but the ABI permits all
                    # uint64 IDs. Convert the checked value to its exact bits.
                    record_id = record.safepoint_id
                    if record_id > 0x7FFFFFFFFFFFFFFF:
                        record_id -= 0x10000000000000000
                    packed_scalars.append4(
                        record_id, instruction_offset, exceptional_offset,
                        record.continuation_id,
                    )
                    packed_scalars.append4(
                        len(record.locations), 0, record.kind, record.flags,
                    )
                    packed_scalars.append2(0, location_index)
                else:
                    record_chunks.append(_STACK_MAP_RECORD_CODEC.pack(
                        record.safepoint_id, instruction_offset, exceptional_offset,
                        record.continuation_id, len(record.locations), 0,
                        record.kind, record.flags, 0, location_index,
                    ))
                payload_size += _STACK_MAP_RECORD_CODEC.size
            if native_pack and len(packed_scalars):
                chunks.append(_pack_stack_map_record_arena(packed_scalars))
                packed_scalars.clear()
            elif record_chunks:
                # Retain final bytes per function, rather than one Python
                # object per safepoint across the entire module.
                chunks.append(b"".join(record_chunks))
            record_chunks.clear()
            del records
        # All records now own their encoded location indices.  These lookup
        # caches have no further reader and need not overlap final payloads.
        location_identities.clear()
        location_indices.clear()
        packed_scalars.close()
        _check_uint(location_count, 32, "location table count")
        chunks[0] = _STACK_MAP_HEADER_CODEC.pack(
            MAGIC, VERSION, ARCH_X86_64, POINTER_SIZE,
            len(ordered_plans), location_count, 0,
        )
        chunks.extend(location_chunks)
        location_chunks.clear()
        return b"".join(chunks), tuple(relocations)
    finally:
        packed_scalars.close()
