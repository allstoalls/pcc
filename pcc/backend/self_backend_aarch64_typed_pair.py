"""Adjacent memory pairing with exact source-form and barrier eligibility."""
from __future__ import annotations

import sys

from pcc.unsafe import int_to_ptr, load_i64

from . import BackendUnavailable
from .self_backend_aarch64_fragments import EMISSION_RECORD_MEMORY_PAIR_BARRIER
from .self_backend_aarch64_semantics import (
    TOKEN_ADDRESS, TOKEN_IMMEDIATE, TOKEN_REGISTER,
    ADDRESS_BASE, ADDRESS_OFFSET, REGISTER_SP, REGISTER_XZR, IMMEDIATE_HASH,
    OPCODE_NAMES,
)

_PAIR_EXCLUSIVE_BEGIN = ("ldaxr", "ldxr", "ldaxp", "ldxp")
_PAIR_EXCLUSIVE_END = ("stlxr", "stxr", "stlxp", "stxp")
_PAIR_KIND_MEMORY = 1
_PAIR_KIND_BEGIN = 2
_PAIR_KIND_END = 4
# Indexed by opcode ID: what the pair loop does with an instruction.
_PAIR_OPCODE_KIND = [
    _PAIR_KIND_MEMORY if name in ("ldr", "str", "ldur", "stur")
    else _PAIR_KIND_BEGIN if name.startswith(_PAIR_EXCLUSIVE_BEGIN)
    else _PAIR_KIND_END if name == "clrex" or name.startswith(_PAIR_EXCLUSIVE_END)
    else 0
    for name in OPCODE_NAMES
]


def _transfer(ctx, record_id):
    opcode = ctx.opcode(record_id)
    if opcode not in ("ldr", "str", "ldur", "stur"):
        return None
    tokens = ctx.operands(record_id)
    if len(tokens) not in (3, 4):
        return None
    reg, address, base = tokens[:3]
    if (reg[0] != TOKEN_REGISTER or not (0 <= reg[1] <= 30 or reg[1] == REGISTER_XZR)
            or base[0] != TOKEN_REGISTER or not (0 <= base[1] <= 30 or base[1] == REGISTER_SP)):
        return None
    offset = 0
    if address == (TOKEN_ADDRESS, ADDRESS_BASE, 1, 0) and len(tokens) == 3:
        pass
    elif address == (TOKEN_ADDRESS, ADDRESS_OFFSET, 2, 0) and len(tokens) == 4:
        immediate = tokens[3]
        if immediate[0] != TOKEN_IMMEDIATE or not immediate[3] & IMMEDIATE_HASH:
            return None
        offset = immediate[1]
    else:
        return None
    if offset % 8:
        return None
    return opcode[:2] + "r", reg[1], base[1], offset


def _pair(ctx, first_id, second_id):
    first = _transfer(ctx, first_id)
    second = _transfer(ctx, second_id)
    if first is None or second is None:
        return None
    opcode, first_reg, base, offset = first
    second_opcode, second_reg, second_base, second_offset = second
    if (opcode == second_opcode == "str" and first_reg == second_reg == REGISTER_XZR
            and base == second_base and second_offset == offset - 8):
        offset, second_offset = second_offset, offset
    if (opcode != second_opcode or base != second_base or second_offset != offset + 8
            or offset < -512 or offset > 504):
        return None
    if opcode == "ldr" and (first_reg == second_reg or first_reg == base or second_reg == base):
        return None
    tokens = [(TOKEN_REGISTER, first_reg, 0, 0), (TOKEN_REGISTER, second_reg, 0, 0)]
    tokens.append((TOKEN_ADDRESS, ADDRESS_OFFSET if offset else ADDRESS_BASE, 2 if offset else 1, 0))
    tokens.append((TOKEN_REGISTER, base, 0, 0))
    if offset:
        tokens.append((TOKEN_IMMEDIATE, offset, 10, IMMEDIATE_HASH))
    return ctx.emit("ldp" if opcode == "ldr" else "stp", tokens)


def pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records, *, enabled=True):
    out = []
    depth = 0
    exclusive = False
    index = 0
    while index < len(records):
        record_id = records[index]
        barrier = ctx.memory_pair_barrier(record_id)
        if barrier is not None:
            if barrier:
                depth += 1
            elif depth <= 0:
                raise BackendUnavailable("self AArch64 memory-pair pass saw an unmatched barrier end")
            else:
                depth -= 1
            index += 1
            continue
        opcode = ctx.opcode(record_id)
        if opcode.startswith(("ldaxr", "ldxr", "ldaxp", "ldxp")):
            exclusive = True
        if (enabled and depth == 0 and not exclusive and index + 1 < len(records)
                and opcode in ("ldr", "str", "ldur", "stur")):
            if ctx.memory_pair_barrier(records[index + 1]) is None:
                paired = _pair(ctx, record_id, records[index + 1])
                if paired is not None:
                    out.append(paired)
                    index += 2
                    continue
        out.append(record_id)
        if opcode == "clrex" or opcode.startswith(("stlxr", "stxr", "stlxp", "stxp")):
            exclusive = False
        index += 1
    if depth != 0:
        raise BackendUnavailable("self AArch64 memory-pair pass saw an unterminated barrier")
    return out


def _native_pair_positions(record_base, header_base, limit: int, records, enabled: bool):
    """Indices of barriers and of exclusive or pairable instructions, or None.

    Every other record is copied unchanged by the pair loop and leaves its
    state alone. Reads the family lane (record lane 1) and the opcode ID
    (header lane 0). An ID outside both arenas or an instruction without a
    known opcode denies the sparse route; the dense loop then raises.
    """
    kinds = _PAIR_OPCODE_KIND
    kind_limit: int = len(kinds)
    wanted: int = _PAIR_KIND_BEGIN | _PAIR_KIND_END
    if enabled:
        wanted |= _PAIR_KIND_MEMORY
    positions = []
    total: int = len(records)
    index: int = 0
    while index < total:
        record_id: int = records[index]
        if record_id < 0 or record_id >= limit:
            return None
        offset: int = record_id * 32
        family: int = load_i64(record_base, offset + 8)
        if family >= 0:
            opcode: int = load_i64(header_base, offset)
            if opcode <= 0 or opcode >= kind_limit:
                return None
            if kinds[opcode] & wanted:
                positions.append(index)
        elif family == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
            positions.append(index)
        index += 1
    return positions


def _sparse_pair_records(ctx, records, positions, enabled=True):
    """pair_adjacent_aarch64_64bit_memory_ops_records over the listed positions.

    Records between positions are copied in runs. A pair consumes the next
    record, so a position below the cursor is skipped.
    """
    out = []
    depth = 0
    exclusive = False
    cursor = 0
    count = len(records)
    # A matching second transfer must itself have a position. Keep the
    # unmodified prefix pending until a barrier or a successful pair edits
    # the stream. Isolated transfers need no operand tuples or output slice.
    position_count = len(positions)
    for position, index in enumerate(positions):
        if index < cursor:
            continue
        record_id = records[index]
        barrier = ctx.memory_pair_barrier(record_id)
        if barrier is not None:
            if barrier:
                depth += 1
            elif depth <= 0:
                raise BackendUnavailable("self AArch64 memory-pair pass saw an unmatched barrier end")
            else:
                depth -= 1
            if cursor < index:
                out.extend(records[cursor:index])
            cursor = index + 1
            continue
        opcode = ctx.opcode(record_id)
        if opcode.startswith(_PAIR_EXCLUSIVE_BEGIN):
            exclusive = True
        if (enabled and depth == 0 and not exclusive and index + 1 < count
                and position + 1 < position_count and positions[position + 1] == index + 1
                and opcode in ("ldr", "str", "ldur", "stur")):
            if ctx.memory_pair_barrier(records[index + 1]) is None:
                paired = _pair(ctx, record_id, records[index + 1])
                if paired is not None:
                    if cursor < index:
                        out.extend(records[cursor:index])
                    out.append(paired)
                    cursor = index + 2
                    continue
        if opcode == "clrex" or opcode.startswith(_PAIR_EXCLUSIVE_END):
            exclusive = False
    if depth != 0:
        raise BackendUnavailable("self AArch64 memory-pair pass saw an unterminated barrier")
    if not cursor:
        return records
    if cursor < count:
        out.extend(records[cursor:])
    return out


def _native_pair_route(ctx, records, enabled):
    """Sparse pairing over the compiled compiler's native storage, or None."""
    from .self_backend_aarch64_fragments import AArch64EmissionFragments
    from .self_backend_aarch64_semantics import AArch64InstructionSemantics
    fragments = ctx.fragments
    semantics = ctx.semantics
    # decoded_limit is nonzero only for the shared owner without per-read
    # verification, the same proof the host candidate routes require.
    if (ctx.decoded_limit == 0 or type(fragments) is not AArch64EmissionFragments
            or type(semantics) is not AArch64InstructionSemantics):
        return None
    raw = fragments.records
    headers = semantics.headers
    if raw._address == 0 or headers._address == 0 or raw._closed or headers._closed:
        return None
    limit = min(raw._length, headers._length) // 4
    # The scan appends nothing; pairing appends only after it finishes.
    positions = _native_pair_positions(int_to_ptr(raw._address), int_to_ptr(headers._address),
                                       limit, records, enabled)
    if positions is None:
        return None
    return _sparse_pair_records(ctx, records, positions, enabled)


def pair_adjacent_aarch64_64bit_memory_ops(fragments, semantics, span, *, enabled=True):
    from .self_backend_aarch64_typed_pass_context import TypedPassContext
    ctx = TypedPassContext(fragments, semantics)
    records = ctx.read_span(span)
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import try_flat_pair
        flat = try_flat_pair(ctx, records, enabled)
        if flat is not None:
            return ctx.write_span(flat)
    sparse = _native_pair_route(ctx, records, enabled)
    if sparse is not None:
        return ctx.write_span(sparse)
    return ctx.write_span(pair_adjacent_aarch64_64bit_memory_ops_records(ctx, records, enabled=enabled))


if sys.implementation.name == "cpython":
    from .self_backend_aarch64_host_flat_sequence import register_flat_methods
    register_flat_methods(sys.modules[__name__], ("_pair", "pair_adjacent_aarch64_64bit_memory_ops", "pair_adjacent_aarch64_64bit_memory_ops_records"))
