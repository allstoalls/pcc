from __future__ import annotations

"""Conservative block-local scalar register allocation for AArch64 Darwin.

The existing stack slot remains allocated for every value.  This pass only
adds an optional register projection for integer/pointer SSA values whose
entire lifetime is proven to stay inside one supported basic block.  Any shape
outside that proof keeps using its slot.

``x1`` through ``x8`` are caller-saved by AAPCS64 and are deliberately unused
by the scalar lowering covered here.  The established instruction emitters use
``x9`` through ``x17`` as scratch registers, while returns use ``x0``.
Float/vector SSA values never become candidates.  Calls are interval barriers:
call results, call operands, and values live across a call stay spilled, while
values whose complete lifetime is before or after the call remain eligible.
PHI values and PHI inputs stay spilled, but unrelated local definitions later
in a PHI block may still use this register projection.

This is a deliberately finite block-local subset of LLVM 20.1.8's
``RegAllocFast.cpp`` model: every value keeps its preassigned spill slot, and a
mapping is installed only when the whole interval is proven safe for x1-x8.

``PCC_SELF_CALLEE_SAVED_REGISTERS`` adds a second pool, ``x19``-``x28``, which
AAPCS64 makes callee-saved and which no emitter touches.  A value in that pool
survives calls, so intervals that cross a call, end at a call operand, or
belong to a scalar function argument may be allocated there; the prologue saves
exactly the pool registers the function uses and every epilogue restores them.
Intervals are function-wide (see ``_function_level_facts``).  In this mode
scalar PHI values and PHI inputs are candidates too: an incoming value is used
at its predecessor's last position, a PHI's interval starts just before its
block (``_append_phi_intervals``), and the edge copy moves between registers
and slots in parallel.  Values a stack-map reload rewrites after a safepoint
stay in their slots (``note_aarch64_reload_destinations``).
"""

import os

from .self_backend_analysis import (
    collect_block_local_last_uses,  # compatibility seam; indexed path never calls it
    is_local_value_ref,
)
from .self_backend_aarch64_darwin_abi import (
    aggregate_passed_indirect,
    assign_abi_arg_regs,
    reg_name_indexed,
)
from .self_backend_aarch64_darwin_mem import (
    emitted_scalar_register_line,
    emitted_scalar_immediate_line,
    emitted_frame_pair_line,
    emitted_memory_instruction_line,
    emitted_move_register_line,
)
from .self_backend_aarch64_darwin_regs import emit_stack_adjust
from .self_backend_call_flags import CALL_FLAG_INDIRECT
from .self_backend_kernel import (
    _scalar_window_is_complete,
    IndexedFunctionKernel,
    TYPE_KIND_ARRAY,
    TYPE_KIND_FP,
    TYPE_KIND_INT,
    TYPE_KIND_PTR,
    TYPE_KIND_STRUCT,
    get_indexed_function_kernel,
)
from .self_backend_ir import (
    I1,
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_ATOMICRMW,
    PARSED_INSTRUCTION_KIND_CMPXCHG,
    PARSED_INSTRUCTION_KIND_EXTRACTVALUE,
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
    PARSED_INSTRUCTION_KIND_CALL,
    PARSED_INSTRUCTION_KIND_CAST,
    PARSED_INSTRUCTION_KIND_FREEZE,
    PARSED_INSTRUCTION_KIND_GEP,
    PARSED_INSTRUCTION_KIND_ICMP,
    PARSED_INSTRUCTION_KIND_FCMP,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_RET,
    PARSED_INSTRUCTION_KIND_RET_VOID,
    PARSED_INSTRUCTION_KIND_SELECT,
    PARSED_INSTRUCTION_KIND_STORE,
    PARSED_INSTRUCTION_KIND_SWITCH,
    PARSED_INSTRUCTION_KIND_SYSCALL6,
    PARSED_INSTRUCTION_KIND_UNREACHABLE,
    PARSED_INSTRUCTION_KINDS,
    ParsedBlock,
    ParsedFunction,
    TypeDesc,
    parsed_function_value_slot_offset,
    parsed_function_value_slot_type,
    text_key_mapping_get,
    text_key_names_equal,
)
from .self_backend_target_passes import (
    AArch64MaddFusion,
    aarch64_madd_fusion_for_product,
)
from .self_backend_unwind import has_landing
from .self_backend_value_arena import CompilerInt2, CompilerInt3, CompilerInt4


_REGISTER_POOL = (1, 2, 3, 4, 5, 6, 7, 8)
# Callee-saved by AAPCS64 (x18 is the Darwin platform register and x29/x30 are
# the frame record), so a value here survives every call.  No emitter uses
# these as scratch; the prologue saves the ones a function is assigned.
_CALLEE_SAVED_POOL = (19, 20, 21, 22, 23, 24, 25, 26, 27, 28)
# x0 is assignable only to argument 0 (see _append_argument_intervals).
_ASSIGNABLE_REGISTERS = (0,) + _REGISTER_POOL + _CALLEE_SAVED_POOL

# Every instruction in an allocated block must be known not to clobber x1-x8.
# Non-candidate floating/vector/aggregate and atomic values still use their
# mandatory slots, but their current AArch64 emitters use only v-registers and
# x9-x17 scratch GPRs, so unrelated scalar intervals may cross them.  Calls
# (including intrinsic calls) are admitted only as clobber positions;
# intervals touching them are rejected below.  An unclassified future kind,
# and the x86_64-only syscall6 shape, reject the whole block.
_POOL_REJECTED_INSTRUCTION_KIND_IDS = (
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
    PARSED_INSTRUCTION_KIND_RET,
    PARSED_INSTRUCTION_KIND_RET_VOID,
    PARSED_INSTRUCTION_KIND_SWITCH,
    PARSED_INSTRUCTION_KIND_SYSCALL6,
    PARSED_INSTRUCTION_KIND_UNREACHABLE,
)


# Intrinsic calls whose emitter commits the result with
# ``commit_allocated_scalar_result`` (self_backend_aarch64_darwin_calls), so
# the result may hold a pool register like any call result. The call itself
# stays a call barrier: on Darwin it is the TLV resolver.
_ALLOCATED_RESULT_INTRINSICS = (
    "llvm.threadlocal.address",
    "llvm.threadlocal.address.p0",
)


def _is_scalar_register_type(value_type: TypeDesc) -> bool:
    return value_type.is_int or value_type.is_ptr


def _register_types_match(left: TypeDesc, right: TypeDesc) -> bool:
    # All pointer projections are one 64-bit GPR even when typed-pointer IR
    # spells different pointees at the definition and use sites.
    if left.is_ptr and right.is_ptr:
        return True
    return left.describe() == right.describe()


def _type_mapping_get(
    mapping: dict[str, TypeDesc], key: str
) -> TypeDesc | None:
    # Recover via the shared incremental text-key index instead of walking the
    # whole mapping: the index is O(1) amortised, keeps the mapping pinned so
    # an id() cannot be recycled under it, and covers both recovery cases the
    # scan covered (`by_id` for dot-numeric spellings, `by_bucket` for plain
    # equality after an inconsistent native hash).  The scan was 12.3 s of a
    # 120 s emit profile on one 10.4 MB module.
    return text_key_mapping_get(mapping, key)


def aarch64_cmpxchg_scalar_projection(
    func: ParsedFunction, block_id: int, position: int,
) -> CompilerInt4:
    """One adjacent, sole integer projection may consume the CAS registers.

    A whole aggregate, another use, another block, or a different producer
    retains the complete aggregate-slot ABI. No atomic operation is removed.
    """
    missing = CompilerInt4(-1, -1, -1, -1)
    if block_id < 0 or position < 0:
        return missing
    kernel = get_indexed_function_kernel(func)
    block: CompilerInt4 = kernel.block_fact(block_id)
    if position + 1 >= block.second:
        return missing
    producer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position)
    consumer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position + 1)
    if (producer.first != PARSED_INSTRUCTION_KIND_CMPXCHG
            or consumer.first != PARSED_INSTRUCTION_KIND_EXTRACTVALUE):
        return missing
    pair = kernel.defined_value_id(block_id, position)
    if pair < 0 or kernel.last_use(block_id, pair) != position + 1:
        return missing
    if (kernel.instruction_use_count(block_id, position + 1) != 1
            or kernel.instruction_use_id(block_id, position + 1, 0) != pair):
        return missing
    extraction = kernel.instruction_data(block_id, position + 1)
    indices = extraction[3]
    if len(indices) != 1 or indices[0] not in (0, 1):
        return missing
    source = kernel.instruction_data(block_id, position)
    value_type = source[4]
    result_type = extraction[4]
    if not value_type.is_int or not result_type.is_int:
        return missing
    expected_width = value_type.width if indices[0] == 0 else 1
    if result_type.width != expected_width:
        return missing
    result = kernel.defined_value_id(block_id, position + 1)
    if result < 0 or kernel.value_slot_offset(result) < 0:
        return missing
    return CompilerInt4(result, kernel.value_type_id(result), indices[0], pair)


def _candidate_definition_type(
    func: ParsedFunction,
    kind_id: int,
    data: tuple,
) -> TypeDesc | None:
    if kind_id == PARSED_INSTRUCTION_KIND_LOAD:
        _dest, value_type, _ptr_type, _ptr = data
        return value_type if _is_scalar_register_type(value_type) else None
    if kind_id == PARSED_INSTRUCTION_KIND_LOAD_ATOMIC:
        value_type = data[1]
        return value_type if value_type.is_int else None
    if kind_id == PARSED_INSTRUCTION_KIND_ATOMICRMW:
        value_type = data[4]
        return value_type if value_type.is_int else None
    if kind_id == PARSED_INSTRUCTION_KIND_BINOP:
        _op, _dest, value_type, _lhs, _rhs = data
        return value_type if value_type.is_int else None
    if kind_id == PARSED_INSTRUCTION_KIND_ICMP:
        _cond, _dest, value_type, _lhs, _rhs = data
        return I1 if _is_scalar_register_type(value_type) else None
    if kind_id == PARSED_INSTRUCTION_KIND_CAST:
        _op, _dest, src_type, _value, dst_type = data
        if _is_scalar_register_type(src_type) and _is_scalar_register_type(dst_type):
            return dst_type
        return None
    if kind_id in (
        PARSED_INSTRUCTION_KIND_SELECT,
        PARSED_INSTRUCTION_KIND_FREEZE,
    ):
        dest = data[0]
        value_type = data[1]
        if not _is_scalar_register_type(value_type):
            return None
        recorded_type = _type_mapping_get(func.value_types, dest)
        if recorded_type is None or not _register_types_match(
            recorded_type, value_type
        ):
            return None
        return value_type
    if kind_id == PARSED_INSTRUCTION_KIND_GEP:
        dest = data[0]
        value_type = _type_mapping_get(func.value_types, dest)
        if value_type is not None and value_type.is_ptr:
            return value_type
    return None


def _candidate_indexed_definition_type_id(
    kernel: IndexedFunctionKernel,
    kind_id: int,
    record_id: int,
    dest_id: int,
) -> int:
    raw: CompilerInt4 = kernel.instruction_record(record_id)
    if kind_id == PARSED_INSTRUCTION_KIND_LOAD_ATOMIC:
        header: CompilerInt4 = kernel.type_header(raw.first)
        return raw.first if header.first == TYPE_KIND_INT else -1
    if kind_id == PARSED_INSTRUCTION_KIND_LOAD:
        header_is_scalar = False
        if type(kernel) is IndexedFunctionKernel:
            header_scalar_id = raw.first
            header_is_scalar = _scalar_window_is_complete(
                kernel.type_scalars, header_scalar_id, 12, 0
            )
            if header_is_scalar:
                header_scalar = kernel.type_scalars.get_unchecked(
                    header_scalar_id * 12 + 0
                )
            else:
                header: CompilerInt4 = kernel.type_header(header_scalar_id)
        else:
            header: CompilerInt4 = kernel.type_header(raw.first)
        return (
            raw.first
            if (header_scalar if header_is_scalar else header.first) == TYPE_KIND_INT or (header_scalar if header_is_scalar else header.first) == TYPE_KIND_PTR
            else -1
        )
    if kind_id == PARSED_INSTRUCTION_KIND_BINOP:
        binop_type_is_scalar = False
        if type(kernel) is IndexedFunctionKernel:
            binop_type_scalar_id = raw.second
            binop_type_is_scalar = _scalar_window_is_complete(
                kernel.type_scalars, binop_type_scalar_id, 12, 0
            )
            if binop_type_is_scalar:
                binop_type_scalar = kernel.type_scalars.get_unchecked(
                    binop_type_scalar_id * 12 + 0
                )
            else:
                binop_type: CompilerInt4 = kernel.type_header(binop_type_scalar_id)
        else:
            binop_type: CompilerInt4 = kernel.type_header(raw.second)
        return (
            raw.second
            if (binop_type_scalar if binop_type_is_scalar else binop_type.first) == TYPE_KIND_INT
            else -1
        )
    if kind_id == PARSED_INSTRUCTION_KIND_ICMP:
        compared_is_scalar = False
        if type(kernel) is IndexedFunctionKernel:
            compared_scalar_id = raw.second
            compared_is_scalar = _scalar_window_is_complete(
                kernel.type_scalars, compared_scalar_id, 12, 0
            )
            if compared_is_scalar:
                compared_scalar = kernel.type_scalars.get_unchecked(
                    compared_scalar_id * 12 + 0
                )
            else:
                compared: CompilerInt4 = kernel.type_header(compared_scalar_id)
        else:
            compared: CompilerInt4 = kernel.type_header(raw.second)
        if (compared_scalar if compared_is_scalar else compared.first) != TYPE_KIND_INT and (compared_scalar if compared_is_scalar else compared.first) != TYPE_KIND_PTR:
            return -1
        return -1 if dest_id < 0 else kernel.value_type_id(dest_id)
    if kind_id == PARSED_INSTRUCTION_KIND_CAST:
        src_header_is_scalar = False
        if type(kernel) is IndexedFunctionKernel:
            src_header_scalar_id = raw.second
            src_header_is_scalar = _scalar_window_is_complete(
                kernel.type_scalars, src_header_scalar_id, 12, 0
            )
            if src_header_is_scalar:
                src_header_scalar = kernel.type_scalars.get_unchecked(
                    src_header_scalar_id * 12 + 0
                )
            else:
                src_header: CompilerInt4 = kernel.type_header(src_header_scalar_id)
        else:
            src_header: CompilerInt4 = kernel.type_header(raw.second)
        dst_header_is_scalar = False
        if type(kernel) is IndexedFunctionKernel:
            dst_header_scalar_id = raw.fourth
            dst_header_is_scalar = _scalar_window_is_complete(
                kernel.type_scalars, dst_header_scalar_id, 12, 0
            )
            if dst_header_is_scalar:
                dst_header_scalar = kernel.type_scalars.get_unchecked(
                    dst_header_scalar_id * 12 + 0
                )
            else:
                dst_header: CompilerInt4 = kernel.type_header(dst_header_scalar_id)
        else:
            dst_header: CompilerInt4 = kernel.type_header(raw.fourth)
        src_kind = (src_header_scalar if src_header_is_scalar else src_header.first)
        dst_kind = (dst_header_scalar if dst_header_is_scalar else dst_header.first)
        if (
            (src_kind == TYPE_KIND_INT or src_kind == TYPE_KIND_PTR)
            and (dst_kind == TYPE_KIND_INT or dst_kind == TYPE_KIND_PTR)
        ):
            return raw.fourth
        return -1
    result_header_is_scalar = False
    if type(kernel) is IndexedFunctionKernel:
        result_header_scalar_id = raw.first
        result_header_is_scalar = _scalar_window_is_complete(
            kernel.type_scalars, result_header_scalar_id, 12, 0
        )
        if result_header_is_scalar:
            result_header_scalar = kernel.type_scalars.get_unchecked(
                result_header_scalar_id * 12 + 0
            )
        else:
            result_header: CompilerInt4 = kernel.type_header(result_header_scalar_id)
    else:
        result_header: CompilerInt4 = kernel.type_header(raw.first)
    result_kind = (result_header_scalar if result_header_is_scalar else result_header.first)
    return (
        raw.first
        if result_kind == TYPE_KIND_INT or result_kind == TYPE_KIND_PTR
        else -1
    )


def _register_type_ids_match(
    kernel: IndexedFunctionKernel, left_id: int, right_id: int
) -> bool:
    if left_id == right_id:
        return True
    left_is_scalar = False
    if type(kernel) is IndexedFunctionKernel:
        left_scalar_id = left_id
        left_is_scalar = _scalar_window_is_complete(
            kernel.type_scalars, left_scalar_id, 12, 0
        )
        if left_is_scalar:
            left_scalar = kernel.type_scalars.get_unchecked(
                left_scalar_id * 12 + 0
            )
        else:
            left: CompilerInt4 = kernel.type_header(left_scalar_id)
    else:
        left: CompilerInt4 = kernel.type_header(left_id)
    right_is_scalar = False
    if type(kernel) is IndexedFunctionKernel:
        right_scalar_id = right_id
        right_is_scalar = _scalar_window_is_complete(
            kernel.type_scalars, right_scalar_id, 12, 0
        )
        if right_is_scalar:
            right_scalar = kernel.type_scalars.get_unchecked(
                right_scalar_id * 12 + 0
            )
        else:
            right: CompilerInt4 = kernel.type_header(right_scalar_id)
    else:
        right: CompilerInt4 = kernel.type_header(right_id)
    return (left_scalar if left_is_scalar else left.first) == TYPE_KIND_PTR and (right_scalar if right_is_scalar else right.first) == TYPE_KIND_PTR


def _text_list_contains(values: list[str], value: str) -> bool:
    for existing in values:
        if text_key_names_equal(existing, value):
            return True
    return False


def _interval_touches_call(
    start: int,
    end: int,
    call_positions: list[int],
) -> bool:
    # A value used as a call operand ends at the call position and must remain
    # spilled: ABI argument setup may overwrite x1-x8 before every operand has
    # been copied.  Strictly pre-call and strictly post-call intervals are safe.
    #
    # Positions are generated in increasing order, so the first position at or
    # after ``start`` decides.  A linear scan here made function-wide
    # allocation quadratic (every interval against every call) on the largest
    # functions.
    low = 0
    high = len(call_positions)
    while low < high:
        middle = (low + high) // 2
        if call_positions[middle] < start:
            low = middle + 1
        else:
            high = middle
    return low < len(call_positions) and call_positions[low] <= end


def call_operands_may_use_caller_registers(kernel: IndexedFunctionKernel, call_id: int) -> bool:
    """Whether a call's operands may live in caller-saved x0-x8.

    True for a direct, non-variadic call to a compiled or runtime function
    whose every argument is a scalar register argument (at most eight GPR
    and eight FP values) and whose result is not returned in memory. Its
    argument setup reads only those operands, and
    ``emit_scalar_register_arguments`` writes them as one parallel move, so
    an operand whose interval ends at the call may stay in a caller-saved
    register. Every other call keeps its operands in x19-x28, as before.
    The allocator and the call emitter use this one predicate.
    """

    header: CompilerInt4 = kernel.call_header(call_id)
    if header.third & 3:
        return False
    callee = kernel.call_texts[header.second]
    if callee.startswith("llvm.") or callee.startswith("pcc_gc_frame_"):
        return False
    return_kind = kernel.type_kind_id(header.first)
    if return_kind == TYPE_KIND_ARRAY or return_kind == TYPE_KIND_STRUCT:
        return False
    # Variadic calls were excluded by flag 2 above; span.second is only
    # their fixed count.
    span: CompilerInt4 = kernel.call_span(call_id)
    gpr_count = 0
    fpr_count = 0
    index = 0
    while index < span.first:
        argument: CompilerInt4 = kernel.call_arg(header.fourth + index)
        kind = kernel.type_kind_id(argument.first)
        if kind == TYPE_KIND_FP:
            fpr_count += 1
        elif kind == TYPE_KIND_PTR:
            gpr_count += 1
        elif kind == TYPE_KIND_INT:
            argument_header: CompilerInt4 = kernel.type_header(argument.first)
            if argument_header.second > 64:
                return False
            gpr_count += 1
        else:
            return False
        index += 1
    return gpr_count <= 8 and fpr_count <= 8


def _simple_call_positions(
    kernel: IndexedFunctionKernel, block_base: list[int], call_barriers: list[int],
) -> set[int]:
    """Classify only calls that can clobber an interval.

    The liveness walk already lists these positions in layout order. Unsafe
    blocks have hard barriers and forwarding tail calls do not return. A
    simple operand can only exempt the call at its own position.
    """
    positions: set[int] = set()
    block_id = 0
    for position in call_barriers:
        while block_id + 1 < len(block_base) and block_base[block_id + 1] <= position:
            block_id += 1
        call_id = kernel.instruction_call_id(block_id, position - block_base[block_id])
        if call_operands_may_use_caller_registers(kernel, call_id):
            positions.add(position)
    return positions


def _returned_value_ids(kernel: IndexedFunctionKernel) -> set[int]:
    """Values a ``ret`` terminator returns."""

    returned: set[int] = set()
    block_id = 0
    while block_id < len(kernel.block_names):
        header: CompilerInt4 = kernel.terminator_header(block_id)
        if header.first == PARSED_INSTRUCTION_KIND_RET:
            try:
                returned.add(kernel.terminator_use_id(block_id, 0))
            except IndexError:
                pass
        block_id += 1
    return returned


def _needs_callee_saved(
    start: int,
    end: int,
    call_positions: list[int],
    simple_calls: set[int] | None,
) -> bool:
    """Whether an interval must take x19-x28.

    A call inside the interval clobbers x0-x17 while the value is live. A
    value whose last use is an operand of a simple call (see
    ``call_operands_may_use_caller_registers``) is read by that call's
    argument setup and is dead afterwards, so it may stay in x0-x8.
    """

    if simple_calls is None or end not in simple_calls:
        return _interval_touches_call(start, end, call_positions)
    if end <= start:
        return False
    return _interval_touches_call(start, end - 1, call_positions)


# Functions above this block count keep the linear-interval rule: the
# refinement walks each flagged value's live blocks once more.
_PRECISE_CALL_CROSSING_BLOCK_LIMIT = 2000


class _PreciseCallCrossing:
    """Whether a value is live across a call strictly inside its interval.

    The linear interval runs from the definition to the last use in layout
    position order; a call in a block between them where the value is dead
    (a cold ``abort`` path) does not clobber anything the value needs. LLVM's
    live intervals have holes there. Liveness is the per-value backward walk
    of ``_function_liveness_facts`` (uses outside the defining block, through
    predecessors, stopping at the defining block), built lazily for the
    values the linear rule flags.
    """

    def __init__(self, kernel, block_base: list[int]) -> None:
        self.kernel = kernel
        self.block_base = block_base
        self.ready = False
        self.predecessors: list[list[int]] = []
        self.def_block: dict[int, int] = {}
        self.use_positions: dict[int, list[int]] = {}
        self.use_blocks: dict[int, list[int]] = {}
        self.extra_uses: list[tuple[int, int]] = []

    def note_extra_use(self, value_id: int, position: int) -> None:
        """A read the instruction stream does not show (a fused ``madd``
        reads its multiply operands at the consumer)."""
        self.extra_uses.append((value_id, position))

    def _block_of(self, position: int) -> int:
        low = 0
        high = len(self.block_base)
        while low + 1 < high:
            middle = (low + high) // 2
            if self.block_base[middle] <= position:
                low = middle
            else:
                high = middle
        return low

    def _note(self, value_id: int, block_id: int, position: int) -> None:
        if value_id < 0:
            return
        if value_id not in self.use_positions:
            self.use_positions[value_id] = []
            self.use_blocks[value_id] = []
        self.use_positions[value_id].append(position)
        self.use_blocks[value_id].append(block_id)

    def _build(self) -> None:
        kernel: IndexedFunctionKernel = self.kernel
        indexed = type(kernel) is IndexedFunctionKernel
        block_count = len(kernel.block_names)
        block_id = 0
        while block_id < block_count:
            self.predecessors.append([])
            block_id += 1
        block_id = 0
        while block_id < block_count:
            successor_count = kernel.cfg_successor_count(block_id)
            successor_index = 0
            while successor_index < successor_count:
                target = kernel.cfg_successor_id(block_id, successor_index)
                if 0 <= target < block_count:
                    self.predecessors[target].append(block_id)
                successor_index += 1
            block_fact: CompilerInt4 = kernel.block_fact(block_id)
            position = self.block_base[block_id]
            instruction_index = 0
            while instruction_index < block_fact.second:
                fact: CompilerInt4 = kernel.instruction_fact_by_id(block_fact.first + instruction_index)
                if fact.first >= 0:
                    self.def_block[fact.first] = block_id
                # The definition and its first two use lanes were loaded
                # together. Only a longer use list needs another arena.
                if indexed:
                    at = position + instruction_index
                    if fact.second > 0:
                        self._note(fact.third, block_id, at)
                    if fact.second == 2:
                        self._note(fact.fourth, block_id, at)
                    elif fact.second > 2:
                        overflow = kernel.instruction_overflow_use_ids
                        index = -fact.fourth - 2
                        stop = index + fact.second - 1
                        while index < stop:
                            self._note(overflow.get_unchecked(index), block_id, at)
                            index += 1
                else:
                    use_count = kernel.instruction_use_count(block_id, instruction_index)
                    use_index = 0
                    while use_index < use_count:
                        self._note(kernel.instruction_use_id(block_id, instruction_index, use_index),
                                   block_id, position + instruction_index)
                        use_index += 1
                instruction_index += 1
            end = position + block_fact.second
            terminator_uses = kernel.terminator_use_count(block_id)
            use_index = 0
            while use_index < terminator_uses:
                self._note(kernel.terminator_use_id(block_id, use_index), block_id, end)
                use_index += 1
            error_span = kernel.inline_error_edge_span(block_id)
            error_index = 0
            while error_index < error_span.second:
                self._note(kernel.inline_error_edge_condition(error_span.first + error_index), block_id, end)
                error_index += 1
            phi_fact = kernel.block_phi_fact(block_id)
            phi_index = 0
            while phi_index < phi_fact.second:
                phi: CompilerInt4 = kernel.phi_record(phi_fact.first + phi_index)
                if phi.first >= 0:
                    self.def_block[phi.first] = block_id
                phi_index += 1
            block_id += 1
        # A phi input is read by the edge copy at its predecessor's end.
        block_id = 0
        while block_id < block_count:
            phi_fact = kernel.block_phi_fact(block_id)
            phi_index = 0
            while phi_index < phi_fact.second:
                phi = kernel.phi_record(phi_fact.first + phi_index)
                incoming_index = 0
                while incoming_index < phi.fourth:
                    incoming = kernel.phi_incoming(phi.third + incoming_index)
                    if 0 <= incoming.second < block_count:
                        predecessor_fact: CompilerInt4 = kernel.block_fact(incoming.second)
                        self._note(incoming.first, incoming.second,
                                   self.block_base[incoming.second] + predecessor_fact.second)
                    incoming_index += 1
                phi_index += 1
            block_id += 1
        for value_id, position in self.extra_uses:
            self._note(value_id, self._block_of(position), position)
        self.ready = True

    def _live_out_blocks(self, value_id: int) -> set[int]:
        home = self.def_block.get(value_id, 0)
        live_in: set[int] = set()
        live_out: set[int] = set()
        pending: list[int] = []
        for block_id in self.use_blocks.get(value_id, []):
            if block_id != home and block_id not in live_in:
                live_in.add(block_id)
                pending.append(block_id)
        while pending:
            block_id = pending.pop()
            for predecessor in self.predecessors[block_id]:
                live_out.add(predecessor)
                if predecessor != home and predecessor not in live_in:
                    live_in.add(predecessor)
                    pending.append(predecessor)
        return live_out

    def crosses(self, value_id: int, start: int, end: int, calls: list[int],
                simple_calls: set[int] | None) -> bool:
        """The linear rule, except that an interior call needs the value live after it."""
        low = 0
        high = len(calls)
        while low < high:
            middle = (low + high) // 2
            if calls[middle] < start:
                low = middle + 1
            else:
                high = middle
        if low >= len(calls) or calls[low] > end:
            return False
        first = calls[low]
        if first == end:
            return simple_calls is None or end not in simple_calls
        if first == start:
            return True
        if not self.ready:
            self._build()
        live_out = self._live_out_blocks(value_id)
        first_block = self._block_of(first)
        if first_block in live_out:
            return True
        # The first interior call in a block decides for every later one.
        # A later use keeps the value live across that first call. An
        # operand at the call itself also needs protection if argument
        # setup uses scratch registers before writing stack arguments.
        bases = self.block_base
        limit = first
        if low + 1 < len(calls) and calls[low + 1] <= end:
            if (simple_calls is None or end not in simple_calls) and _interval_touches_call(end, end, calls):
                return True
            # Intersect each remaining live block or local use prefix with
            # sorted calls. Scanning every use at each call was quadratic on
            # large cold paths laid out between a definition and its uses.
            limit = min(end - 1, calls[-1])
            for block in live_out:
                if block > first_block and bases[block] <= limit:
                    last = min(limit, bases[block + 1] - 1) if block + 1 < len(bases) else limit
                    if _interval_touches_call(bases[block], last, calls):
                        return True
        positions = self.use_positions.get(value_id, ())
        blocks = self.use_blocks.get(value_id, ())
        for index in range(len(positions)):
            block = blocks[index]
            if block < first_block or bases[block] > limit:
                continue
            last = positions[index]
            if simple_calls is not None and last in simple_calls:
                last -= 1
            if block == first_block:
                if last >= first:
                    return True
            elif last >= bases[block] and _interval_touches_call(bases[block], min(last, limit), calls):
                return True
        return False


def _call_crossing_needs_callee_saved(
    precise: _PreciseCallCrossing | None,
    value_id: int,
    start: int,
    end: int,
    call_positions: list[int],
    simple_calls: set[int] | None,
) -> bool:
    if precise is None:
        return _needs_callee_saved(start, end, call_positions, simple_calls)
    return precise.crosses(value_id, start, end, call_positions, simple_calls)


def _extend_aarch64_madd_operand_liveness(
    func: ParsedFunction,
    block_id: int,
    block_name: str,
    override_ids: list[int],
    override_positions: list[int],
) -> None:
    """Keep delayed multiply inputs live until their fused consumer."""

    kernel = get_indexed_function_kernel(func)

    for fusion in func.aarch64_madd_fusions:
        if not text_key_names_equal(fusion.block_name, block_name):
            continue
        for operand in (fusion.mul_lhs, fusion.mul_rhs):
            operand_id = kernel.value_id(operand)
            if operand_id < 0:
                continue
            last_use = kernel.last_use(block_id, operand_id)
            override_index = 0
            while override_index < len(override_ids):
                if override_ids[override_index] == operand_id:
                    last_use = override_positions[override_index]
                    break
                override_index += 1
            if last_use is not None and last_use < fusion.consumer_index:
                if override_index < len(override_ids):
                    override_positions[override_index] = fusion.consumer_index
                else:
                    override_ids.append(operand_id)
                    override_positions.append(fusion.consumer_index)


def _slots_overlap(
    left_offset: int,
    left_size: int,
    right_offset: int,
    right_size: int,
) -> bool:
    left_start = left_offset - left_size
    right_start = right_offset - right_size
    return left_start < right_offset and right_start < left_offset


def _aarch64_madd_operand_survives_to_consumer(
    func: ParsedFunction,
    block_id: int,
    fusion: AArch64MaddFusion,
    operand: str,
) -> bool:
    # An allocated x1-x8 projection has had its interval extended above and is
    # therefore authoritative even if stack-slot preparation reused its old
    # spill slot after the original multiply.
    kernel = get_indexed_function_kernel(func)
    operand_id = kernel.value_id(operand)
    if operand_id >= 0 and kernel.value_register(operand_id) is not None:
        return True

    operand_offset = (
        -1 if operand_id < 0 else kernel.value_slot_offset(operand_id)
    )
    if operand_offset < 0:
        # Constants do not need storage.  An unresolved local-looking value is
        # not a constant proof and must fail closed.
        return not is_local_value_ref(operand)

    if block_id < 0:
        return False
    block_fact: CompilerInt4 = kernel.block_fact(block_id)
    index = fusion.producer_index
    while index < fusion.consumer_index:
        instruction_fact: CompilerInt4 = kernel.instruction_fact_by_id(
            block_fact.first + index
        )
        dest_id = instruction_fact.first
        dest = None if dest_id < 0 else kernel.value_name(dest_id)
        if (
            dest is not None
            and not text_key_names_equal(dest, operand)
            and not (
                index == fusion.producer_index
                and text_key_names_equal(dest, fusion.product)
            )
        ):
            dest_offset = kernel.value_slot_offset(dest_id)
            operand_layout: CompilerInt4 = kernel.type_layout(
                kernel.value_slot_type_id(operand_id)
            )
            dest_layout: CompilerInt4 = kernel.type_layout(
                kernel.value_slot_type_id(dest_id)
            )
            if dest_offset >= 0 and _slots_overlap(
                operand_offset,
                operand_layout.first,
                dest_offset,
                dest_layout.first,
            ):
                return False
        index += 1
    return True


def _aarch64_madd_fusion_storage_is_safe(
    func: ParsedFunction,
    fusion: AArch64MaddFusion,
) -> bool:
    kernel = get_indexed_function_kernel(func)
    block_id = kernel.block_id(fusion.block_name)
    if block_id < 0:
        return False
    return _aarch64_madd_operand_survives_to_consumer(
        func, block_id, fusion, fusion.mul_lhs
    ) and _aarch64_madd_operand_survives_to_consumer(
        func, block_id, fusion, fusion.mul_rhs
    )


_FUNCTION_INTERVALS_ENV = "PCC_SELF_FUNCTION_LIVE_INTERVALS"
_CALL_RESULTS_ENV = "PCC_SELF_CALL_RESULT_REGISTERS"


def boolean_register_lowering_enabled() -> bool:
    """Keep the throughput-rejected boolean lowering available for diagnostics."""
    value = str(os.environ.get("PCC_SELF_BOOLEAN_REGISTER_LOWERING", "") or "").strip().lower()
    return value in ("1", "true", "yes", "on")


def call_result_registers_enabled() -> bool:
    """Admit scalar call results as register candidates.

    A call result arrives in ``x0``.  Today every one is stored to its slot and
    reloaded at each use, even when nothing between the call and the last use
    can clobber x1-x8.  With this on, a result whose interval after the call
    touches no other call is committed with one ``mov`` into its pool register
    and its uses read that register; the slot stays allocated but is not
    written.  Results that cross another call, aggregate/indirect returns,
    planned tail calls and functions outside the indexed slot projection keep
    the slot path unchanged.

    Off by default while it is being qualified: unset, the emitter takes the
    byte-identical slot path.
    """
    value = str(os.environ.get(_CALL_RESULTS_ENV, "") or "").strip().lower()
    return value in ("1", "true", "yes", "on")


_CALLEE_SAVED_ENV = "PCC_SELF_CALLEE_SAVED_REGISTERS"


def callee_saved_registers_enabled() -> bool:
    """Allocate function-wide intervals over x1-x8 and callee-saved x19-x28.

    On by default.  ``PCC_SELF_CALLEE_SAVED_REGISTERS=0`` restores the
    block-local x1-x8 allocator selected by the two flags above, byte for
    byte (the emitter's operand selection keyed on this mode is off too).
    """
    value = str(os.environ.get(_CALLEE_SAVED_ENV, "") or "").strip().lower()
    return value not in ("0", "false", "no", "off")


def function_live_intervals_enabled() -> bool:
    """Widen live intervals from one block to the whole function.

    The candidate filter below is unchanged in either mode; only the interval
    each candidate is given differs.  Block-locally a value is live from its
    definition to its last use inside the defining block, and any use in
    another block disqualifies it.  Function-level, the interval runs to the
    last use anywhere, positions are numbered across the whole function, and a
    call anywhere in that span is still a barrier.  SSA guarantees a definition
    dominates every non-PHI use, so no dominator tree is needed; layout order
    over-approximates the paths in between, which can only reject.

    Off by default while it is being qualified: unset, the emitter takes the
    byte-identical block-local path.
    """

    value = str(os.environ.get(_FUNCTION_INTERVALS_ENV, "") or "").strip().lower()
    return value in ("1", "true", "yes", "on")


def _note_use_block(use_blocks: dict[int, list[int]], value_id: int, block_id: int) -> None:
    blocks = use_blocks.get(value_id)
    if blocks is None:
        use_blocks[value_id] = [block_id]
    elif blocks[len(blocks) - 1] != block_id:
        blocks.append(block_id)


# Host-only diagnostic seam. The adapter owns installation and restoration;
# the standalone implementation guard is also the native pruning boundary.
import sys
if sys.implementation.name == "cpython":
    _HOST_FACTS_STRUCTURE_OBSERVER = None


def _function_level_facts(
    kernel: IndexedFunctionKernel,
) -> tuple[
    list[int], dict[int, int], list[int], list[bool], list[int], list[int],
    dict[int, int],
]:
    """Global positions, function-wide last uses and barriers.

    Each block owns ``count + 1`` positions: its instructions, then its
    terminator.  A block the block-local scan would skip (an unclassified or
    rejected instruction kind) contributes every one of its positions as a
    barrier, so no interval may span it.  Besides the merged barrier list, the
    call positions and those unsafe-block ("hard") positions are returned
    separately: a callee-saved register survives a call but not an
    unclassified instruction.

    The last use is *not* the last textual use.  A value defined before a loop
    and used inside it is live at every point of the loop, including positions
    after its last textual use, because the back edge will bring control to
    that use again; a layout-order range ended there, let another value take
    the register in the tail of the loop, and left the value's stack slot
    unwritten at a safepoint the stack map believed it was live at -- the
    collector then read garbage (SIGBUS in ``freestanding_allocator``).  So the
    range end is the maximum of the last textual use and the end of every block
    the value is live-out of, from the standard backward dataflow
    ``live_in = upward_exposed | (live_out - defs)``; ``live_out = union of
    successors' live_in``.  This is what LLVM's ``liveintervals`` computes.
    """

    block_base: list[int] = []
    block_end: list[int] = []
    last_use: dict[int, int] = {}
    barriers: list[int] = []
    call_positions: list[int] = []
    hard_barriers: list[int] = []
    block_safe: list[bool] = []
    # SSA: each value has one defining block, so liveness is computed per
    # value by walking back from its uses (below) rather than as per-block
    # live sets.  Per-block sets held every value live across every block --
    # O(blocks x values) -- which pushed a Stage2 emit worker past its memory
    # share on the module initializers, the largest functions pcc emits.
    def_block: dict[int, int] = {}
    use_blocks: dict[int, list[int]] = {}
    position = 0
    block_id = 0
    while block_id < len(kernel.block_names):
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        block_base.append(position)
        safe = True
        instruction_index = 0
        while instruction_index < block_fact.second:
            metadata_is_scalar = False
            if type(kernel) is IndexedFunctionKernel:
                metadata_scalar_id = block_fact.first + instruction_index
                metadata_is_scalar = _scalar_window_is_complete(
                    kernel.instruction_metadata, metadata_scalar_id, 4, 0
                )
                if metadata_is_scalar:
                    metadata_scalar = kernel.instruction_metadata.get_unchecked(
                        metadata_scalar_id * 4 + 0
                    )
                else:
                    metadata: CompilerInt4 = kernel.instruction_metadata_by_id(metadata_scalar_id)
            else:
                metadata: CompilerInt4 = kernel.instruction_metadata_by_id(block_fact.first + instruction_index)
            if (
                not 0 <= (metadata_scalar if metadata_is_scalar else metadata.first) < len(PARSED_INSTRUCTION_KINDS)
                or (metadata_scalar if metadata_is_scalar else metadata.first) in _POOL_REJECTED_INSTRUCTION_KIND_IDS
            ):
                safe = False
            instruction_index += 1
        block_safe.append(safe)
        instruction_index = 0
        while instruction_index < block_fact.second:
            metadata_is_scalar = False
            if type(kernel) is IndexedFunctionKernel:
                metadata_scalar_id = block_fact.first + instruction_index
                metadata_is_scalar = _scalar_window_is_complete(
                    kernel.instruction_metadata, metadata_scalar_id, 4, 0
                )
                if metadata_is_scalar:
                    metadata_scalar = kernel.instruction_metadata.get_unchecked(
                        metadata_scalar_id * 4 + 0
                    )
                else:
                    metadata = kernel.instruction_metadata_by_id(metadata_scalar_id)
            else:
                metadata = kernel.instruction_metadata_by_id(block_fact.first + instruction_index)
            if not safe or (metadata_scalar if metadata_is_scalar else metadata.first) == PARSED_INSTRUCTION_KIND_CALL:
                barriers.append(position)
                if not safe:
                    hard_barriers.append(position)
                else:
                    call_positions.append(position)
            instruction_fact_is_scalar = False
            if type(kernel) is IndexedFunctionKernel:
                instruction_fact_scalar_id = block_fact.first + instruction_index
                instruction_fact_is_scalar = _scalar_window_is_complete(
                    kernel.instruction_facts, instruction_fact_scalar_id, 4, 0
                )
                if instruction_fact_is_scalar:
                    instruction_fact_scalar = kernel.instruction_facts.get_unchecked(
                        instruction_fact_scalar_id * 4 + 0
                    )
                else:
                    instruction_fact: CompilerInt4 = kernel.instruction_fact_by_id(instruction_fact_scalar_id)
            else:
                instruction_fact: CompilerInt4 = kernel.instruction_fact_by_id(block_fact.first + instruction_index)
            destination = (instruction_fact_scalar if instruction_fact_is_scalar else instruction_fact.first)
            if destination >= 0:
                def_block[destination] = block_id
            use_index = 0
            use_count = kernel.instruction_use_count(block_id, instruction_index)
            while use_index < use_count:
                used = kernel.instruction_use_id(block_id, instruction_index, use_index)
                last_use[used] = position
                _note_use_block(use_blocks, used, block_id)
                use_index += 1
            position += 1
            instruction_index += 1
        if not safe:
            barriers.append(position)
            hard_barriers.append(position)
        try:
            used = kernel.terminator_use_id(block_id, 0)
            last_use[used] = position
            _note_use_block(use_blocks, used, block_id)
        except IndexError:
            pass
        block_end.append(position)
        position += 1
        block_id += 1

    # A phi is defined on entry to its block, and each incoming value is read
    # by the edge copy emitted with its predecessor's terminator, so that
    # value is used at the predecessor's last position.
    block_id = 0
    while block_id < len(kernel.block_names):
        phi_fact = kernel.block_phi_fact(block_id)
        phi_index = 0
        while phi_index < phi_fact.second:
            phi: CompilerInt4 = kernel.phi_record(phi_fact.first + phi_index)
            if phi.first >= 0:
                def_block[phi.first] = block_id
            incoming_index = 0
            while incoming_index < phi.fourth:
                incoming = kernel.phi_incoming(phi.third + incoming_index)
                if incoming.first >= 0 and 0 <= incoming.second < len(block_end):
                    end = block_end[incoming.second]
                    if last_use.get(incoming.first, -1) < end:
                        last_use[incoming.first] = end
                    _note_use_block(use_blocks, incoming.first, incoming.second)
                incoming_index += 1
            phi_index += 1
        block_id += 1

    # Successors from the indexed terminators: br/br_cond targets and the
    # switch default plus its cases.
    successors: list[list[int]] = []
    block_id = 0
    while block_id < len(kernel.block_names):
        header: CompilerInt4 = kernel.terminator_header(block_id)
        span: CompilerInt4 = kernel.terminator_span(block_id)
        targets: list[int] = []
        if header.fourth >= 0:
            targets.append(header.fourth)
        if span.first >= 0:
            targets.append(span.first)
        case_index = 0
        while case_index < span.third:
            case = kernel.terminator_case(span.second + case_index)
            if case.second >= 0:
                targets.append(case.second)
            case_index += 1
        # An inline error edge leaves the block mid-way to its error target.
        # Treating the target as a block successor over-approximates the
        # values live at the edge, which can only lengthen intervals.
        error_span = kernel.inline_error_edge_span(block_id)
        error_index = 0
        while error_index < error_span.second:
            error_target = kernel.inline_error_edge_target(
                error_span.first + error_index
            )
            if error_target >= 0:
                targets.append(error_target)
            error_index += 1
        successors.append(targets)
        block_id += 1

    predecessors: list[list[int]] = [[] for _ in successors]
    block_id = 0
    while block_id < len(successors):
        for target in successors[block_id]:
            if 0 <= target < len(predecessors):
                predecessors[target].append(block_id)
        block_id += 1

    # Backward liveness per value.  A use outside the defining block makes the
    # value live into that block (SSA: a use in the defining block follows the
    # definition); a block the value is live into makes it live out of every
    # predecessor, and live into each predecessor that is not the defining
    # block.  This is the fixpoint ``live_in = upward_exposed |
    # (live_out - defs)``, ``live_out = union of successors' live_in``, solved
    # one value at a time.  A value live out of a block is live through that
    # block's last position (for a loop latch that extends the range across
    # the back edge); a value live into a block is live from its first
    # position -- layout order need not follow dominance, so such a block may
    # precede the definition.
    # The -1 value ID aliases the unvisited stamp and depends on previous
    # values' walks.  Custom IDs/seeds can expose hash, equality or indexing
    # calls.  In either case retain the original traversal for every value.
    cache_enabled = len(use_blocks) > 1
    if cache_enabled:
        for value_id in def_block:
            if type(value_id) is not int:
                cache_enabled = False
                break
        for value_id in use_blocks:
            if type(value_id) is not int or value_id == -1:
                cache_enabled = False
                break
    if cache_enabled:
        for value_id in use_blocks:
            for seed in use_blocks[value_id]:
                if type(seed) is not int:
                    cache_enabled = False
                    break
    # Home is -1 or a block index, so this pair has a collision-free integer
    # key: (home + 1) * block_count + seed.  Keep at most block_count entries;
    # once full, new keys take the old walk without evicting useful summaries.
    graph_low: dict[int, int] = {}
    graph_high: dict[int, int] = {}
    first_live: dict[int, int] = {}
    visited: list[int] = [-1] * len(successors)
    pending: list[int] = []
    facts_observe = False
    summary_enabled = cache_enabled and type(kernel) is IndexedFunctionKernel
    import sys
    if sys.implementation.name == "cpython":
        _facts_observer = _HOST_FACTS_STRUCTURE_OBSERVER
        _facts_sample = None
        if _facts_observer is not None:
            # The observer counts the established value walks and memo drains.
            # Keep that contract even when begin declines or observation fails.
            summary_enabled = False
            try:
                _facts_sample = _facts_observer.begin(
                    def_block, use_blocks, predecessors, block_base, block_end
                )
                facts_observe = _facts_sample is not None
            except BaseException:
                try:
                    _facts_observer.fail()
                except BaseException:
                    pass
    # Only exact production kernels with canonical, nonnegative values may
    # reorder private graph work. Collection and every accessor above remain
    # in their original order; custom/negative IDs and seeds retain that path.
    if summary_enabled:
        for value_id in use_blocks:
            if value_id < 0:
                summary_enabled = False
                break
            for seed in use_blocks[value_id]:
                if not 0 <= seed < len(predecessors):
                    summary_enabled = False
                    break

    summary_low: dict[int, int] = {}
    summary_high: dict[int, int] = {}
    if summary_enabled:
        # Group only value IDs, never per-value reachability sets. Identical
        # sole-seed queries keep the existing bounded memo. A shared home with
        # differing/multiple seeds offers reuse, but need not have overlapping
        # closures: in the zero-overlap case Tarjan adds bounded linear work.
        home_values: dict[int, list[int]] = {}
        home_seed: dict[int, int] = {}
        summary_index: list[int] = []
        summary_link: list[int] = []
        summary_component: list[int] = []
        summary_touched: list[int] = []
        summary_active: list[int] = []
        summary_nodes: list[int] = []
        summary_edges: list[int] = []
        summary_members: list[int] = []
        component_low: list[int] = []
        component_high: list[int] = []
        group_values: list[int] = []
        summary_complete = False
        try:
            for value_id in use_blocks:
                home = def_block.get(value_id, -1)
                query_seed = -1
                query_multiple = False
                for seed in use_blocks[value_id]:
                    if seed != home:
                        if query_seed < 0:
                            query_seed = seed
                        elif seed != query_seed:
                            query_multiple = True
                if query_seed >= 0:
                    if home not in home_values:
                        home_values[home] = []
                        home_seed[home] = query_seed
                    home_values[home].append(value_id)
                    if query_multiple or query_seed != home_seed[home]:
                        home_seed[home] = -2
            for home in home_values:
                group_values = home_values[home]
                if len(group_values) < 2 or home_seed[home] != -2:
                    continue
                if not summary_index:
                    summary_index = [-1] * len(predecessors)
                    summary_link = [-1] * len(predecessors)
                    summary_component = [-1] * len(predecessors)
                # Iterative Tarjan on inverse CFG edges with home removed.
                # Arrays are allocated once; only touched vertices are reset
                # between homes. The active/DFS/member stacks total O(B).
                for value_id in group_values:
                    for seed in use_blocks[value_id]:
                        if seed == home or summary_index[seed] >= 0:
                            continue
                        summary_index[seed] = len(summary_touched)
                        summary_link[seed] = summary_index[seed]
                        summary_touched.append(seed)
                        summary_active.append(seed)
                        summary_nodes.append(seed)
                        summary_edges.append(0)
                        while summary_nodes:
                            node_id = summary_nodes[-1]
                            edge_index = summary_edges[-1]
                            if edge_index < len(predecessors[node_id]):
                                predecessor = predecessors[node_id][edge_index]
                                summary_edges[-1] = edge_index + 1
                                if predecessor == home:
                                    continue
                                if summary_index[predecessor] < 0:
                                    summary_index[predecessor] = len(summary_touched)
                                    summary_link[predecessor] = summary_index[predecessor]
                                    summary_touched.append(predecessor)
                                    summary_active.append(predecessor)
                                    summary_nodes.append(predecessor)
                                    summary_edges.append(0)
                                elif summary_component[predecessor] < 0:
                                    if summary_index[predecessor] < summary_link[node_id]:
                                        summary_link[node_id] = summary_index[predecessor]
                                continue
                            summary_nodes.pop()
                            summary_edges.pop()
                            if summary_link[node_id] == summary_index[node_id]:
                                component_id = len(component_low)
                                # Assign every member before folding edges,
                                # so an internal cycle never reads an unfinished
                                # component's extrema. Other targets are done.
                                while True:
                                    member_id = summary_active.pop()
                                    summary_component[member_id] = component_id
                                    summary_members.append(member_id)
                                    if member_id == node_id:
                                        break
                                lowest = -1
                                highest = -1
                                for member_id in summary_members:
                                    base = block_base[member_id]
                                    if lowest < 0 or base < lowest:
                                        lowest = base
                                    for predecessor in predecessors[member_id]:
                                        # Even an edge cut at home makes the
                                        # value live through home's block_end.
                                        end = block_end[predecessor]
                                        if end > highest:
                                            highest = end
                                        if predecessor != home:
                                            target_component = summary_component[predecessor]
                                            if target_component != component_id:
                                                low = component_low[target_component]
                                                high = component_high[target_component]
                                                if low < lowest:
                                                    lowest = low
                                                if high > highest:
                                                    highest = high
                                component_low.append(lowest)
                                component_high.append(highest)
                                summary_members.clear()
                            if summary_nodes:
                                parent_id = summary_nodes[-1]
                                if summary_link[node_id] < summary_link[parent_id]:
                                    summary_link[parent_id] = summary_link[node_id]
                    lowest = -1
                    highest = -1
                    for seed in use_blocks[value_id]:
                        if seed != home:
                            component_id = summary_component[seed]
                            low = component_low[component_id]
                            high = component_high[component_id]
                            if lowest < 0 or low < lowest:
                                lowest = low
                            if high > highest:
                                highest = high
                    summary_low[value_id] = lowest
                    summary_high[value_id] = highest
                for member_id in summary_touched:
                    summary_index[member_id] = -1
                    summary_link[member_id] = -1
                    summary_component[member_id] = -1
                summary_touched.clear()
                component_low.clear()
                component_high.clear()
            summary_complete = True
        finally:
            # Release graph scratch on success and on failure, including a
            # partially discovered SCC. Only O(V) scalar results survive to
            # the original value-order publication below.
            group_values.clear()
            home_values.clear()
            home_seed.clear()
            summary_index.clear()
            summary_link.clear()
            summary_component.clear()
            summary_touched.clear()
            summary_active.clear()
            summary_nodes.clear()
            summary_edges.clear()
            summary_members.clear()
            component_low.clear()
            component_high.clear()
            if not summary_complete:
                summary_low.clear()
                summary_high.clear()

    for value_id in use_blocks:
        home = def_block.get(value_id, -1)
        lowest = -1
        textual_highest = last_use[value_id]
        if summary_enabled and value_id in summary_low:
            # Publish all dictionaries in the original use/value order; a
            # graph maximum must never absorb another value's textual use.
            lowest = summary_low[value_id]
            highest = summary_high[value_id]
            if textual_highest > highest:
                highest = textual_highest
            last_use[value_id] = highest
            if lowest >= 0:
                first_live[value_id] = lowest
            continue
        highest = textual_highest
        if cache_enabled:
            highest = -1
        for block_id in use_blocks[value_id]:
            if block_id != home and visited[block_id] != value_id:
                visited[block_id] = value_id
                pending.append(block_id)
        cache_key = -1
        cache_miss = False
        if cache_enabled and len(pending) == 1:
            seed = pending[0]
            cache_key = (home + 1) * len(successors) + seed
            cached_low = graph_low.get(cache_key, -1)
            if cached_low >= 0:
                lowest = cached_low
                highest = graph_high[cache_key]
                pending.pop()
            elif len(graph_low) < len(successors):
                cache_miss = True
        # Disabled observation pays only one local predicate per value.
        # Enabled observation retains the explicit native pruning guard and
        # executes the identical business body before recording a whole row.
        if facts_observe:
            import sys
            if sys.implementation.name == "cpython":
                if _facts_sample is not None:
                    _facts_query = False
                    try:
                        _facts_query = _facts_observer.query(
                            _facts_sample, home, bool(pending),
                            cache_enabled and cache_key >= 0 and cached_low >= 0,
                        )
                    except BaseException:
                        _facts_sample = None
                        facts_observe = False
                        try:
                            _facts_observer.fail()
                        except BaseException:
                            pass
                    if _facts_query:
                        while pending:
                            block_id = pending.pop()
                            base = block_base[block_id]
                            if lowest < 0 or base < lowest:
                                lowest = base
                            for predecessor in predecessors[block_id]:
                                end = block_end[predecessor]
                                if end > highest:
                                    highest = end
                                if predecessor != home and visited[predecessor] != value_id:
                                    visited[predecessor] = value_id
                                    pending.append(predecessor)
                            try:
                                _facts_more = _facts_observer.row(
                                    _facts_sample, block_id, len(predecessors[block_id])
                                )
                            except BaseException:
                                _facts_more = False
                                _facts_sample = None
                                try:
                                    _facts_observer.fail()
                                except BaseException:
                                    pass
                            if not _facts_more:
                                facts_observe = False
                                break
        while pending:
            block_id = pending.pop()
            base = block_base[block_id]
            if lowest < 0 or base < lowest:
                lowest = base
            for predecessor in predecessors[block_id]:
                end = block_end[predecessor]
                if end > highest:
                    highest = end
                if predecessor != home and visited[predecessor] != value_id:
                    visited[predecessor] = value_id
                    pending.append(predecessor)
        if cache_miss:
            # Cache only graph extrema: different values at this same seed
            # can have different textual or PHI last-use positions.
            graph_low[cache_key] = lowest
            graph_high[cache_key] = highest
        if cache_enabled and textual_highest > highest:
            highest = textual_highest
        last_use[value_id] = highest
        if lowest >= 0:
            first_live[value_id] = lowest
    summary_low.clear()
    summary_high.clear()
    facts_result = (
        block_base,
        last_use,
        barriers,
        block_safe,
        call_positions,
        hard_barriers,
        first_live,
    )
    import sys
    if sys.implementation.name == "cpython":
        if _facts_sample is not None:
            try:
                _facts_observer.complete(_facts_sample)
            except BaseException:
                try:
                    _facts_observer.fail()
                except BaseException:
                    pass
    return facts_result


def _linear_scan_assign(kernel, intervals: list[tuple[int, int, int]]) -> None:
    """Assign pool registers to sorted intervals, evicting the longest."""

    intervals.sort(key=lambda interval: (interval[0], interval[1], interval[2]))
    active: list[tuple[int, int, int]] = []
    free_registers = list(_REGISTER_POOL)
    for start, end, value_id in intervals:
        still_active: list[tuple[int, int, int]] = []
        for active_end, active_id, register_index in active:
            # Uses are materialized before the current definition is
            # committed, so an interval ending at this instruction can
            # safely donate its register to the new result.
            if active_end <= start:
                free_registers.append(register_index)
            else:
                still_active.append((active_end, active_id, register_index))
        active = still_active
        free_registers.sort()

        register_index: int | None = None
        if free_registers:
            register_index = free_registers.pop(0)
        elif active:
            spill_index = 0
            index = 1
            while index < len(active):
                if active[index][0] > active[spill_index][0]:
                    spill_index = index
                index += 1
            spill_end, spill_id, spill_register = active[spill_index]
            if spill_end > end:
                # Allocation is finalized before emission.  Removing this
                # mapping makes the displaced value's definition and uses
                # take the pre-existing stack-slot path; no runtime spill
                # instruction has to be synthesized here.
                kernel.clear_value_register(spill_id)
                active.pop(spill_index)
                register_index = spill_register
        if register_index is None:
            continue
        kernel.set_value_register(value_id, register_index)
        active.append((end, value_id, register_index))


def _linear_scan_assign_pools(
    kernel,
    intervals: list[tuple[int, int, int, bool]],
    fixed_registers: dict[int, int],
    callee_pool=_CALLEE_SAVED_POOL,
) -> list[int]:
    """Two-pool linear scan; return the callee-saved registers it assigned.

    An interval flagged ``needs_callee_saved`` (it crosses a call, ends at a
    call operand, or is a function argument) may only take x19-x28.  Every
    other interval prefers x1-x8, which cost nothing to preserve, and falls
    back to x19-x28.  Eviction follows ``_linear_scan_assign``: the
    furthest-ending active interval holding a register this interval may use
    is displaced to its stack slot when it outlives this one.
    """

    intervals.sort(key=lambda interval: (interval[0], interval[1], interval[2]))
    active: list[tuple[int, int, int]] = []
    free_caller = list(_REGISTER_POOL)
    free_callee = list(callee_pool)
    for start, end, value_id, needs_callee_saved in intervals:
        still_active: list[tuple[int, int, int]] = []
        for active_end, active_id, register_index in active:
            # Uses are materialized before the current definition is
            # committed, so an interval ending at this instruction can
            # safely donate its register to the new result.
            if active_end <= start:
                if register_index == 0:
                    # x0 belongs to argument 0 only; it is never pooled.
                    continue
                if register_index >= _CALLEE_SAVED_POOL[0]:
                    free_callee.append(register_index)
                else:
                    free_caller.append(register_index)
            else:
                still_active.append((active_end, active_id, register_index))
        active = still_active
        free_caller.sort()
        free_callee.sort()

        register_index = -1
        fixed = fixed_registers.get(value_id, -1)
        x0_taken = False
        for active_item in active:
            if active_item[2] == 0:
                x0_taken = True
        if fixed == 0 and not needs_callee_saved and not x0_taken:
            register_index = 0
        elif fixed > 0 and not needs_callee_saved and fixed in free_caller:
            free_caller.remove(fixed)
            register_index = fixed
        elif not needs_callee_saved and free_caller:
            register_index = free_caller.pop(0)
        elif free_callee:
            register_index = free_callee.pop(0)
        else:
            spill_index = -1
            index = 0
            while index < len(active):
                if (
                    active[index][2] != 0
                    and (
                        not needs_callee_saved
                        or active[index][2] >= _CALLEE_SAVED_POOL[0]
                    )
                ) and (
                    spill_index < 0 or active[index][0] > active[spill_index][0]
                ):
                    spill_index = index
                index += 1
            if spill_index >= 0 and active[spill_index][0] > end:
                # As in ``_linear_scan_assign``: the displaced value takes the
                # stack-slot path for its definition and every use.
                spill_end, spill_id, spill_register = active.pop(spill_index)
                kernel.clear_value_register(spill_id)
                register_index = spill_register
        if register_index < 0:
            continue
        kernel.set_value_register(value_id, register_index)
        active.append((end, value_id, register_index))

    used = [False] * len(_CALLEE_SAVED_POOL)
    for _start, _end, value_id, _needs in intervals:
        register_index = kernel.value_register(value_id)
        if register_index is not None and register_index >= _CALLEE_SAVED_POOL[0]:
            used[register_index - _CALLEE_SAVED_POOL[0]] = True
    return [
        _CALLEE_SAVED_POOL[index]
        for index in range(len(_CALLEE_SAVED_POOL))
        if used[index]
    ]


def _is_noop_word_cast(kernel, cast_record: CompilerInt4) -> bool:
    """A cast whose 64-bit result has exactly its source's bits."""

    op = kernel.call_texts[cast_record.first]
    if op != "ptrtoint" and op != "inttoptr" and op != "bitcast":
        return False
    for type_id in (cast_record.second, cast_record.fourth):
        header: CompilerInt4 = kernel.type_header(type_id)
        if header.first == TYPE_KIND_PTR:
            continue
        if header.first == TYPE_KIND_INT and header.second == 64:
            continue
        return False
    return True



def defined_by_narrow_load(kernel: IndexedFunctionKernel, value_id: int) -> bool:
    """Whether ``value_id`` is an i8/i16/i32 load result.

    LDRB/LDRH/LDR W and their unscaled, acquire and stack-reload forms all
    zero the register's upper bits, so the 64-bit register holds the value
    zero-extended. Arguments and call results do not (AAPCS64 leaves their
    upper 32 bits unspecified).
    """
    if value_id < 0:
        return False
    header: CompilerInt4 = kernel.type_header(kernel.value_type_id(value_id))
    if header.first != TYPE_KIND_INT or header.second not in (8, 16, 32):
        return False
    block_id = kernel.value_scalars.get_unchecked(value_id * 8)
    position = kernel.definition_position(value_id)
    if block_id < 0 or position < 0:
        return False
    block: CompilerInt4 = kernel.block_fact(block_id)
    if position >= block.second:
        return False
    metadata: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position)
    return metadata.first == PARSED_INSTRUCTION_KIND_LOAD or metadata.first == PARSED_INSTRUCTION_KIND_LOAD_ATOMIC


def zero_byte_gep_base(kernel: IndexedFunctionKernel, record_id: int) -> CompilerInt2:
    """Return (pointer type, source ref) for an exact byte-address identity.

    Only one literal-zero index is admitted. Dynamic offsets, other layouts
    and reload destinations retain the existing allocation/emission paths.
    """
    header: CompilerInt4 = kernel.gep_header(record_id)
    span: CompilerInt4 = kernel.gep_span(record_id)
    element: CompilerInt4 = kernel.type_header(header.first)
    if element.first != TYPE_KIND_INT or element.second != 8 or span.first != 1:
        return CompilerInt2(-1, -1)
    index: CompilerInt2 = kernel.gep_index(header.fourth)
    index_type: CompilerInt4 = kernel.type_header(index.first)
    if (index.second >= 0 or index_type.first != TYPE_KIND_INT
            or not 0 < index_type.second <= 64
            or kernel.call_texts[-index.second - 1] != "0"):
        return CompilerInt2(-1, -1)
    return CompilerInt2(header.second, header.third)


def _alias_root(parent: dict[int, int], value_id: int) -> int:
    root = value_id
    while parent.get(root, root) != root:
        root = parent[root]
    return root


_COALESCE_CHECK_LIMIT = 4096


def _phi_coalescing_pairs(kernel) -> list[tuple[int, int]]:
    """(phi, incoming value) pairs in block and phi order.

    A phi and an incoming value that share one register make that edge's
    copy a no-op (``_phi_copy_schedule`` skips a copy whose source and
    destination keys are equal).
    """

    pairs: list[tuple[int, int]] = []
    block_id = 0
    while block_id < len(kernel.block_names):
        phi_fact = kernel.block_phi_fact(block_id)
        phi_index = 0
        while phi_index < phi_fact.second:
            phi = kernel.phi_record(phi_fact.first + phi_index)
            if phi.first >= 0:
                incoming_index = 0
                while incoming_index < phi.fourth:
                    incoming = kernel.phi_incoming(phi.third + incoming_index)
                    if incoming.first >= 0 and incoming.first != phi.first:
                        pairs.append((phi.first, incoming.first))
                    incoming_index += 1
            phi_index += 1
        block_id += 1
    return pairs


def _groups_disjoint(
    left: list[int], right: list[int], span: dict[int, tuple[int, int]],
) -> bool:
    """Whether no member interval of ``left`` overlaps one of ``right``.

    Intervals follow the scan's donation rule: one ending at a position may
    hand its register to one starting there.  A pair too large to check is
    treated as overlapping.
    """

    if len(left) * len(right) > _COALESCE_CHECK_LIMIT:
        return False
    for left_id in left:
        left_start, left_end = span[left_id]
        for right_id in right:
            right_start, right_end = span[right_id]
            if not (left_end <= right_start or right_end <= left_start):
                return False
    return True


def _merge_alias_groups(
    intervals: list[tuple[int, int, int, bool]],
    alias_pairs: list[tuple[int, int]],
    coalesce_pairs: list[tuple[int, int]] | None = None,
) -> tuple[list[tuple[int, int, int, bool]], dict[int, list[int]]]:
    """Coalesce no-op casts with their sources into one register group.

    SSA values are never modified, and a no-op word cast's result holds its
    source's bits, so the pair may share one register for the union of their
    intervals.  Each group is keyed by its smallest value id; only candidates
    (values with an interval) are merged.

    ``coalesce_pairs`` (a phi and an incoming value) hold different values,
    so their groups merge only when no member interval of one overlaps a
    member interval of the other: the register then holds each value only
    while it is live, and the edge copy between them disappears.
    """

    has_interval: set[int] = set()
    span: dict[int, tuple[int, int]] = {}
    for start, end, value_id, _needs in intervals:
        has_interval.add(value_id)
        span[value_id] = (start, end)
    parent: dict[int, int] = {}
    for dest_id, source_id in alias_pairs:
        if dest_id not in has_interval or source_id not in has_interval:
            continue
        dest_root = _alias_root(parent, dest_id)
        source_root = _alias_root(parent, source_id)
        if dest_root == source_root:
            continue
        if dest_root < source_root:
            parent[source_root] = dest_root
        else:
            parent[dest_root] = source_root
    if coalesce_pairs:
        group_list: dict[int, list[int]] = {}
        for _start, _end, value_id, _needs in intervals:
            root = _alias_root(parent, value_id)
            if root not in group_list:
                group_list[root] = []
            group_list[root].append(value_id)
        for left_id, right_id in coalesce_pairs:
            if left_id not in has_interval or right_id not in has_interval:
                continue
            left_root = _alias_root(parent, left_id)
            right_root = _alias_root(parent, right_id)
            if left_root == right_root:
                continue
            if not _groups_disjoint(group_list[left_root], group_list[right_root], span):
                continue
            keep = left_root
            drop = right_root
            if right_root < left_root:
                keep = right_root
                drop = left_root
            parent[drop] = keep
            moved = group_list.pop(drop)
            group_list[keep].extend(moved)

    group_start: dict[int, int] = {}
    group_end: dict[int, int] = {}
    group_needs: dict[int, bool] = {}
    members: dict[int, list[int]] = {}
    order: list[int] = []
    for start, end, value_id, needs in intervals:
        root = _alias_root(parent, value_id)
        if root not in members:
            members[root] = []
            order.append(root)
            group_start[root] = start
            group_end[root] = end
            group_needs[root] = needs
        else:
            if start < group_start[root]:
                group_start[root] = start
            if end > group_end[root]:
                group_end[root] = end
            if needs:
                group_needs[root] = True
        members[root].append(value_id)
    merged: list[tuple[int, int, int, bool]] = []
    for root in order:
        merged.append((group_start[root], group_end[root], root, group_needs[root]))
    return merged, members


def _publish_group_registers(
    kernel,
    group_intervals: list[tuple[int, int, int, bool]],
    members: dict[int, list[int]],
) -> list[int]:
    """Give every group member its root's register; return used x19-x28."""

    used = [False] * len(_CALLEE_SAVED_POOL)
    for _start, _end, root, _needs in group_intervals:
        register_index = kernel.value_register(root)
        for value_id in members[root]:
            if register_index is None:
                kernel.clear_value_register(value_id)
            else:
                kernel.set_value_register(value_id, register_index)
        if register_index is not None and register_index >= _CALLEE_SAVED_POOL[0]:
            used[register_index - _CALLEE_SAVED_POOL[0]] = True
    return [
        _CALLEE_SAVED_POOL[index]
        for index in range(len(_CALLEE_SAVED_POOL))
        if used[index]
    ]


def _append_argument_intervals(
    func: ParsedFunction,
    kernel,
    phi_input_ids: set[int],
    global_last_use: dict[int, int],
    hard_barriers: list[int],
    call_barriers: list[int],
    reload_offsets: set[int],
    intervals: list[tuple[int, int, int, bool]],
    fixed_registers: dict[int, int],
    simple_calls: set[int] | None = None,
    precise: _PreciseCallCrossing | None = None,
) -> None:
    """Add register-passed scalar arguments as candidates.

    An argument is defined on entry (position -1) and is committed by the
    prologue.  One whose interval crosses a call is restricted to x19-x28,
    so that its commit can never overwrite another incoming argument
    register that the prologue has yet to read.  Any other argument stays in
    the register it arrived in (``fixed_registers``): its commit is no move
    at all, and x0, which only calls and returns write, is used for nothing
    else.
    """

    arg_types = [arg.type for arg in func.args]
    arg_regs = assign_abi_arg_regs(arg_types)
    arg_index = 0
    while arg_index < len(func.args):
        arg = func.args[arg_index]
        regs = arg_regs[arg_index]
        arg_index += 1
        if len(regs) != 1 or regs[0][0] not in ("x", "w"):
            continue
        if aggregate_passed_indirect(arg.type):
            continue
        value_id = kernel.value_id(arg.name)
        if value_id < 0 or value_id in phi_input_ids:
            continue
        if kernel.alloca_offset(value_id) >= 0:
            continue
        type_id = kernel.value_type_id(value_id)
        if type_id < 0:
            continue
        header: CompilerInt4 = kernel.type_header(type_id)
        if header.first != TYPE_KIND_PTR and not (
            header.first == TYPE_KIND_INT
            and header.second in (1, 8, 16, 32, 64)
        ):
            continue
        slot_offset = kernel.value_slot_offset(value_id)
        if slot_offset < 0 or slot_offset in reload_offsets:
            continue
        last_use = global_last_use.get(value_id)
        if last_use is None or last_use < 0:
            continue
        if _interval_touches_call(0, last_use, hard_barriers):
            continue
        crosses_call = _call_crossing_needs_callee_saved(
            precise, value_id, 0, last_use, call_barriers, simple_calls,
        )
        if not crosses_call:
            fixed_registers[value_id] = int(regs[0][1:])
        intervals.append((-1, last_use, value_id, crosses_call))


def _append_phi_intervals(
    kernel,
    block_id: int,
    block_base: list[int],
    global_last_use: dict[int, int],
    first_live: dict[int, int],
    hard_barriers: list[int],
    call_barriers: list[int],
    reload_offsets: set[int],
    intervals: list[tuple[int, int, int, bool]],
    simple_calls: set[int] | None = None,
    precise: _PreciseCallCrossing | None = None,
) -> None:
    """Add a block's scalar phi results as candidates.

    A phi is written by the edge copies at the end of each predecessor, so
    its interval starts one position before its block.  Every value live
    into the block is defined earlier and so overlaps it; a value whose last
    use is a predecessor's final position may donate its register, which
    makes that edge copy a no-op.  Clobbers are scanned from the block on:
    the copies run after the predecessor's last call.
    """

    phi_fact = kernel.block_phi_fact(block_id)
    phi_index = 0
    while phi_index < phi_fact.second:
        phi: CompilerInt4 = kernel.phi_record(phi_fact.first + phi_index)
        header_is_scalar = False
        if type(kernel) is IndexedFunctionKernel:
            header_scalar_id = phi.second
            header_is_scalar = _scalar_window_is_complete(
                kernel.type_scalars, header_scalar_id, 12, 0
            )
            if header_is_scalar:
                header_scalar = kernel.type_scalars.get_unchecked(
                    header_scalar_id * 12 + 0
                )
            else:
                header: CompilerInt4 = kernel.type_header(header_scalar_id)
        else:
            header: CompilerInt4 = kernel.type_header(phi.second)
        if (header_scalar if header_is_scalar else header.first) == TYPE_KIND_ARRAY or (header_scalar if header_is_scalar else header.first) == TYPE_KIND_STRUCT:
            # An aggregate phi sends the whole edge down the slot-only path.
            return
        phi_index += 1
    base = block_base[block_id]
    start = base - 1
    phi_index = 0
    while phi_index < phi_fact.second:
        phi = kernel.phi_record(phi_fact.first + phi_index)
        phi_index += 1
        value_id = phi.first
        if value_id < 0:
            continue
        header = kernel.type_header(phi.second)
        if header.first != TYPE_KIND_PTR and not (
            header.first == TYPE_KIND_INT and header.second in (1, 8, 16, 32, 64)
        ):
            continue
        recorded_type_id = kernel.value_type_id(value_id)
        if recorded_type_id < 0 or not _register_type_ids_match(
            kernel, recorded_type_id, phi.second
        ):
            continue
        slot_offset = kernel.value_slot_offset(value_id)
        if slot_offset < 0 or slot_offset in reload_offsets:
            continue
        last_use = global_last_use.get(value_id)
        if last_use is None or last_use < base:
            continue
        if first_live.get(value_id, start) < start:
            continue
        if _interval_touches_call(base, last_use, hard_barriers):
            continue
        intervals.append(
            (
                start,
                last_use,
                value_id,
                _call_crossing_needs_callee_saved(
                    precise, value_id, base, last_use, call_barriers, simple_calls,
                ),
            )
        )


def _branch_condition_candidates(kernel: IndexedFunctionKernel, reads: dict[int, int]) -> dict[int, int]:
    """Compares a block's ``br_cond`` can take from the flags.

    An integer or pointer icmp that is its block's last instruction, and
    whose only use in the function is that block's ``br_cond``, needs no i1:
    the compare sets NZCV and the terminator branches on it.  Nothing is
    emitted between the two but a safepoint label and its ``nop``; the edge
    copies after the branch move values without touching the flags.
    Returns ``{icmp value id: block id}``.
    """

    candidates: dict[int, int] = {}
    block_id = 0
    while block_id < len(kernel.block_names):
        header: CompilerInt4 = kernel.terminator_header(block_id)
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        if (
            header.first == PARSED_INSTRUCTION_KIND_BR_COND
            and header.third >= 0
            and block_fact.second > 0
        ):
            last_id = block_fact.first + block_fact.second - 1
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(last_id)
            fact: CompilerInt4 = kernel.instruction_fact_by_id(last_id)
            if (
                metadata.first == PARSED_INSTRUCTION_KIND_ICMP
                and fact.first == header.third
            ):
                icmp: CompilerInt4 = kernel.instruction_record(metadata.second)
                type_header: CompilerInt4 = kernel.type_header(icmp.second)
                if type_header.first == TYPE_KIND_PTR or (
                    type_header.first == TYPE_KIND_INT
                    and type_header.second in (1, 8, 16, 32, 64)
                ):
                    candidates[fact.first] = block_id
                    reads[fact.first] = 0
                    # A preceding AND can feed a fused test. Include the
                    # possible local input now, before proving sole use.
                    if block_fact.second >= 2:
                        if icmp.third >= 0 and icmp.fourth < 0:
                            reads[icmp.third] = 0
                        elif icmp.fourth >= 0 and icmp.third < 0:
                            reads[icmp.fourth] = 0
        block_id += 1
    return candidates


def _error_edge_condition_candidates(kernel: IndexedFunctionKernel, reads: dict[int, int]) -> dict[int, int]:
    """Compares that the inline error edge right after them can take from the
    flags.

    The edge of a checked call is emitted directly after its trigger. When
    the trigger is an integer or pointer icmp, no other edge stands between
    the two and nothing else uses the i1, the edge branches on the compare as
    a ``br_cond`` does. Returns ``{icmp value id: block id}``.
    """

    candidates: dict[int, int] = {}
    block_id = 0
    while block_id < len(kernel.block_names):
        error_span: CompilerInt2 = kernel.inline_error_edge_span(block_id)
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        previous_trigger = -1
        error_index = 0
        while error_index < error_span.second:
            edge_id = error_span.first + error_index
            trigger = kernel.inline_error_edge_trigger(edge_id)
            if trigger != previous_trigger:
                condition = kernel.inline_error_edge_condition(edge_id)
                icmp_id = block_fact.first + trigger
                metadata: CompilerInt4 = kernel.instruction_metadata_by_id(icmp_id)
                fact: CompilerInt4 = kernel.instruction_fact_by_id(icmp_id)
                if (
                    metadata.first == PARSED_INSTRUCTION_KIND_ICMP
                    and condition >= 0
                    and fact.first == condition
                ):
                    icmp: CompilerInt4 = kernel.instruction_record(metadata.second)
                    type_header: CompilerInt4 = kernel.type_header(icmp.second)
                    if type_header.first == TYPE_KIND_PTR or (
                        type_header.first == TYPE_KIND_INT
                        and type_header.second in (1, 8, 16, 32, 64)
                    ):
                        candidates[condition] = block_id
                        reads[condition] = 0
            previous_trigger = trigger
            error_index += 1
        block_id += 1
    return candidates


def _select_condition_candidates(kernel: IndexedFunctionKernel, reads: dict[int, int]) -> dict[int, str]:
    """Compares that the select or widening right after them can take from the flags.

    An integer or pointer icmp immediately followed, in its block, by a
    select of an integer (8 to 64 bits) or pointer whose condition is that
    icmp, and with no other use in the function, needs no i1: the compare
    sets NZCV and the csel reads it. Only the select's operand moves and
    loads are emitted between the two. In the same way a ``zext`` of the icmp to
    32 or 64 bits becomes one cset. Returns ``{icmp value id: predicate}``.
    """

    candidates: dict[int, str] = {}
    block_id = 0
    while block_id < len(kernel.block_names):
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        # Only an adjacent SELECT or CAST can consume these flags. Prove the
        # metadata range once per block before reading just its opcode.
        scalar_kinds = (type(kernel) is IndexedFunctionKernel and block_fact.first >= 0
                        and _scalar_window_is_complete(
                            kernel.instruction_metadata,
                            block_fact.first + block_fact.second - 1, 4, 0,
                        ))
        index = 0
        while index + 1 < block_fact.second:
            icmp_id = block_fact.first + index
            if scalar_kinds:
                next_kind = kernel.instruction_metadata.get_unchecked((icmp_id + 1) * 4)
                if next_kind != PARSED_INSTRUCTION_KIND_SELECT and next_kind != PARSED_INSTRUCTION_KIND_CAST:
                    index += 1
                    continue
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(icmp_id)
            following: CompilerInt4 = kernel.instruction_metadata_by_id(icmp_id + 1)
            if (
                metadata.first == PARSED_INSTRUCTION_KIND_ICMP
                and following.first == PARSED_INSTRUCTION_KIND_SELECT
            ):
                fact: CompilerInt4 = kernel.instruction_fact_by_id(icmp_id)
                icmp: CompilerInt4 = kernel.instruction_record(metadata.second)
                select: CompilerInt4 = kernel.instruction_record(following.second)
                compared: CompilerInt4 = kernel.type_header(icmp.second)
                selected: CompilerInt4 = kernel.type_header(select.first)
                if (
                    fact.first >= 0
                    and select.second == fact.first
                    and select.third != fact.first
                    and select.fourth != fact.first
                    and (
                        compared.first == TYPE_KIND_PTR
                        or (compared.first == TYPE_KIND_INT
                            and compared.second in (1, 8, 16, 32, 64))
                    )
                    and (
                        selected.first == TYPE_KIND_PTR
                        or (selected.first == TYPE_KIND_INT
                            and selected.second in (8, 16, 32, 64))
                    )
                ):
                    candidates[fact.first] = kernel.call_texts[icmp.first]
                    reads[fact.first] = 0
            elif (
                metadata.first == PARSED_INSTRUCTION_KIND_ICMP
                and following.first == PARSED_INSTRUCTION_KIND_CAST
            ):
                fact: CompilerInt4 = kernel.instruction_fact_by_id(icmp_id)
                icmp: CompilerInt4 = kernel.instruction_record(metadata.second)
                cast: CompilerInt4 = kernel.instruction_record(following.second)
                compared: CompilerInt4 = kernel.type_header(icmp.second)
                widened: CompilerInt4 = kernel.type_header(cast.fourth)
                if (
                    fact.first >= 0
                    and cast.third == fact.first
                    and kernel.call_texts[cast.first] == "zext"
                    and (compared.first == TYPE_KIND_PTR
                         or (compared.first == TYPE_KIND_INT and compared.second in (1, 8, 16, 32, 64)))
                    and widened.first == TYPE_KIND_INT
                    and widened.second in (32, 64)
                ):
                    candidates[fact.first] = kernel.call_texts[icmp.first]
                    reads[fact.first] = 0
            index += 1
        block_id += 1
    return candidates


def _plan_condition_fusions(func: ParsedFunction, kernel: IndexedFunctionKernel) -> None:
    """Check branch, select and masked-compare readers in one traversal.

    Count instruction operands only for possible fusions. An edge reader
    other than the candidate's owning branch or error edge always disqualifies
    the value, even when it is the first use encountered in layout order.
    """
    reads: dict[int, int] = {}
    branches = _branch_condition_candidates(kernel, reads)
    selects = _select_condition_candidates(kernel, reads)
    checks = _error_edge_condition_candidates(kernel, reads)
    if not reads:
        return
    block_id = 0
    while block_id < len(kernel.block_names):
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        instruction_index = 0
        while instruction_index < block_fact.second:
            use_count = kernel.instruction_use_count(block_id, instruction_index)
            use_index = 0
            while use_index < use_count:
                used = kernel.instruction_use_id(block_id, instruction_index, use_index)
                if used in reads:
                    reads[used] += 1
                use_index += 1
            instruction_index += 1
        if kernel.terminator_use_count(block_id) == 1:
            used = kernel.terminator_use_id(block_id, 0)
            if used in reads and branches.get(used, -1) != block_id:
                reads[used] = 2
        phi_fact: CompilerInt2 = kernel.block_phi_fact(block_id)
        phi_index = 0
        while phi_index < phi_fact.second:
            phi: CompilerInt4 = kernel.phi_record(phi_fact.first + phi_index)
            incoming_index = 0
            while incoming_index < phi.fourth:
                incoming: CompilerInt2 = kernel.phi_incoming(phi.third + incoming_index)
                if incoming.first in reads:
                    reads[incoming.first] = 2
                incoming_index += 1
            phi_index += 1
        error_span: CompilerInt2 = kernel.inline_error_edge_span(block_id)
        error_index = 0
        while error_index < error_span.second:
            condition = kernel.inline_error_edge_condition(error_span.first + error_index)
            if condition in reads:
                # The first edge of a check is its own; any other reader needs
                # the i1.
                reads[condition] = 1 if condition in checks and reads[condition] == 0 else 2
            error_index += 1
        block_id += 1

    for value_id in branches:
        if reads[value_id] == 0:
            func.aarch64_fused_branch_values[value_id] = branches[value_id]
    for value_id in selects:
        if reads[value_id] == 1:
            func.aarch64_fused_select_values[value_id] = selects[value_id]
    _masked_test_fusions(func, kernel, func.aarch64_fused_branch_values, reads)
    for value_id in checks:
        if reads[value_id] == 1 and value_id not in branches:
            func.aarch64_fused_branch_values[value_id] = checks[value_id]


def _integer_literal(text: str) -> int | None:
    body = text[1:] if text.startswith("-") else text
    if not body or not body.isdigit():
        return None
    return int(text)


def _masked_test_fusions(
    func: ParsedFunction, kernel: IndexedFunctionKernel, fused: dict[int, int], reads: dict[int, int],
) -> None:
    """Fused compares of a masked value that select as one ``tst``.

    LLVM's AArch64 selection matches ``(icmp eq/ne (and x, C), 0)`` and
    ``(icmp eq/ne (and x, C), C)`` for a single-bit ``C`` as ``tst x, #C``
    with the branch on Z.  Here the ``and`` must be its block's
    second-to-last instruction, directly before the fused compare (so no
    value is defined between its read of ``x`` and the ``tst``), its only use
    in the function must be that compare, ``C`` must be a logical immediate
    of the compare's width, and the compare must be a 32- or 64-bit integer
    one.  Fills the ``aarch64_test_*`` fields and
    ``aarch64_folded_test_ands``.
    """

    from .arm64_encode import EncodeError, _logical_imm

    for icmp_id in fused:
        block_id = fused[icmp_id]
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        if block_fact.second < 2:
            continue
        last_id = block_fact.first + block_fact.second - 1
        metadata: CompilerInt4 = kernel.instruction_metadata_by_id(last_id)
        icmp: CompilerInt4 = kernel.instruction_record(metadata.second)
        predicate = kernel.call_texts[icmp.first]
        if predicate != "eq" and predicate != "ne":
            continue
        header: CompilerInt4 = kernel.type_header(icmp.second)
        if header.first != TYPE_KIND_INT or (header.second != 32 and header.second != 64):
            continue
        width = header.second
        if icmp.third >= 0 and icmp.fourth < 0:
            and_id = icmp.third
            constant_text = kernel.call_texts[-icmp.fourth - 1]
        elif icmp.fourth >= 0 and icmp.third < 0:
            and_id = icmp.fourth
            constant_text = kernel.call_texts[-icmp.third - 1]
        else:
            continue
        if reads.get(and_id, 0) != 1:
            continue
        previous: CompilerInt4 = kernel.instruction_metadata_by_id(last_id - 1)
        if previous.first != PARSED_INSTRUCTION_KIND_BINOP:
            continue
        previous_fact: CompilerInt4 = kernel.instruction_fact_by_id(last_id - 1)
        if previous_fact.first != and_id:
            continue
        binop: CompilerInt4 = kernel.instruction_record(previous.second)
        if kernel.call_texts[binop.first] != "and" or binop.second != icmp.second:
            continue
        if binop.third >= 0 and binop.fourth < 0:
            source_id = binop.third
            mask_text = kernel.call_texts[-binop.fourth - 1]
        elif binop.fourth >= 0 and binop.third < 0:
            source_id = binop.fourth
            mask_text = kernel.call_texts[-binop.third - 1]
        else:
            continue
        mask = _integer_literal(mask_text)
        constant = _integer_literal(constant_text)
        if mask is None or constant is None:
            continue
        modulus = 1 << width
        mask = mask % modulus
        constant = constant % modulus
        try:
            _logical_imm(mask, width == 64)
        except EncodeError:
            continue
        if constant == 0:
            flags = predicate
        elif constant == mask and (mask & (mask - 1)) == 0:
            # (x & bit) == bit exactly when the masked value is nonzero.
            flags = "ne" if predicate == "eq" else "eq"
        else:
            continue
        func.aarch64_test_sources[icmp_id] = source_id
        func.aarch64_test_masks[icmp_id] = mask
        func.aarch64_test_predicates[icmp_id] = flags
        func.aarch64_folded_test_ands[and_id] = icmp_id


def aarch64_zero_test_operand(kernel, icmp: CompilerInt4) -> int:
    """SSA operand of an exact i32/i64/pointer eq/ne-zero comparison.

    Only the already-proven sole-use terminal compare may use this result.
    Narrow integers retain their existing normalization and compare path.
    """
    predicate = kernel.call_texts[icmp.first]
    if predicate != "eq" and predicate != "ne":
        return -1
    header: CompilerInt4 = kernel.type_header(icmp.second)
    if header.first == TYPE_KIND_PTR:
        literal = "null"
    elif header.first == TYPE_KIND_INT and (header.second == 32 or header.second == 64):
        literal = "0"
    else:
        return -1
    if icmp.fourth < 0 and icmp.third >= 0:
        if kernel.call_texts[-icmp.fourth - 1] == literal:
            return icmp.third
    if icmp.third < 0 and icmp.fourth >= 0:
        if kernel.call_texts[-icmp.third - 1] == literal:
            return icmp.fourth
    return -1


_FRAMELESS_INSTRUCTION_KIND_IDS = (
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_CAST,
    PARSED_INSTRUCTION_KIND_FREEZE,
    PARSED_INSTRUCTION_KIND_GEP,
    PARSED_INSTRUCTION_KIND_ICMP,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_SELECT,
    PARSED_INSTRUCTION_KIND_STORE,
)
_FRAMELESS_TERMINATOR_KIND_IDS = (
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
    PARSED_INSTRUCTION_KIND_RET,
    PARSED_INSTRUCTION_KIND_RET_VOID,
    PARSED_INSTRUCTION_KIND_SWITCH,
    PARSED_INSTRUCTION_KIND_UNREACHABLE,
)


def _value_needs_slot(func: ParsedFunction, kernel, value_id: int) -> bool:
    """True when emitting ``value_id`` touches its stack slot."""

    if value_id < 0 or kernel.value_slot_id(value_id) < 0:
        return False
    if allocated_scalar_register_indexed(
        kernel, value_id, kernel.value_type_id(value_id)
    ) >= 0:
        return False
    if value_id in func.aarch64_fused_branch_values:
        return False
    if value_id in func.aarch64_fused_select_values:
        return False
    if value_id in func.aarch64_folded_test_ands:
        return False
    return aarch64_madd_fusion_for_product(func, kernel.value_name(value_id)) is None


def _is_unchanged_argument_tail_call(func: ParsedFunction, kernel, call_id: int) -> bool:
    """An already-proven sibling call forwards the original register ABI.

    No argument permutation, coercion, attribute or stack argument is admitted.
    The call never returns to this frame, so its clobber does not require
    preserving these unchanged inputs in callee-saved registers.
    """
    if call_id not in func.aarch64_tail_call_ids or len(func.args) > 8:
        return False
    header: CompilerInt4 = kernel.call_header(call_id)
    span: CompilerInt4 = kernel.call_span(call_id)
    # The address of an indirect callee needs a register that no argument uses.
    if header.third & CALL_FLAG_INDIRECT or span.first != len(func.args):
        return False
    for index in range(span.first):
        actual: CompilerInt4 = kernel.call_arg(header.fourth + index)
        formal = func.args[index]
        if (actual.second != kernel.value_id(formal.name)
                or actual.first != kernel.intern_type(formal.type)
                or actual.third != -1 or actual.fourth):
            return False
    return True


def _is_frameless_sibling_call(func: ParsedFunction, kernel, call_id: int) -> bool:
    """A planned sibling call a frameless function may make.

    Its operands are scalar register arguments (the simple-call predicate),
    so their setup is one parallel move into x0-x7 with no stack argument,
    and nothing is live after it: the transfer never returns to this
    function. An unchanged-argument forward is the case with no move.
    """
    if call_id not in func.aarch64_tail_call_ids:
        return False
    if _is_unchanged_argument_tail_call(func, kernel, call_id):
        return True
    return call_operands_may_use_caller_registers(kernel, call_id)


def _unchanged_tail_positions(func: ParsedFunction, kernel, block_base) -> set[int]:
    """Positions of planned sibling calls. None returns, so no value is live
    across one: they are not call barriers (each operand already ends at
    its call)."""
    positions: set[int] = set()
    if not func.aarch64_tail_call_ids:
        return positions
    for block_id in range(len(kernel.block_names)):
        block: CompilerInt4 = kernel.block_fact(block_id)
        if block.second == 0:
            continue
        last: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + block.second - 1)
        if last.first == PARSED_INSTRUCTION_KIND_CALL:
            if _is_frameless_sibling_call(func, kernel, last.second):
                positions.add(block_base[block_id] + block.second - 1)
    return positions


def _is_frameless_leaf(func: ParsedFunction, kernel) -> bool:
    """Whether the function can run without a frame record or stack.

    Only integer/pointer loads, stores and arithmetic with branches and
    returns, and every argument, phi and result in a register: then nothing
    addresses a slot through x29, no call needs LR saved, and no callee-saved
    register was assigned.  Anything else keeps the frame.
    """

    if func.aarch64_callee_saved or func.is_vararg:
        return False
    if kernel.hidden_sret_slot_id >= 0:
        return False
    arg_types = [arg.type for arg in func.args]
    arg_regs = assign_abi_arg_regs(arg_types)
    arg_index = 0
    while arg_index < len(func.args):
        arg = func.args[arg_index]
        regs = arg_regs[arg_index]
        arg_index += 1
        value_id = kernel.value_id(arg.name)
        if value_id < 0 or kernel.value_slot_id(value_id) < 0:
            continue
        if len(regs) != 1 or aggregate_passed_indirect(arg.type):
            return False
        if _value_needs_slot(func, kernel, value_id):
            return False
    block_id = 0
    while block_id < len(kernel.block_names):
        header: CompilerInt4 = kernel.terminator_header(block_id)
        if header.first not in _FRAMELESS_TERMINATOR_KIND_IDS:
            return False
        error_edge_span: CompilerInt2 = kernel.inline_error_edge_span(block_id)
        if error_edge_span.second:
            return False
        phi_fact = kernel.block_phi_fact(block_id)
        phi_index = 0
        while phi_index < phi_fact.second:
            phi: CompilerInt4 = kernel.phi_record(phi_fact.first + phi_index)
            if _value_needs_slot(func, kernel, phi.first):
                return False
            phi_index += 1
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        instruction_index = 0
        while instruction_index < block_fact.second:
            instruction_id = block_fact.first + instruction_index
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(instruction_id)
            if metadata.first == PARSED_INSTRUCTION_KIND_CALL:
                if not _is_frameless_sibling_call(func, kernel, metadata.second):
                    return False
                # The sibling transfer materializes no result or return PC in
                # this frame. Its old result slot is never addressed.
                instruction_index += 1
                continue
            if metadata.first not in _FRAMELESS_INSTRUCTION_KIND_IDS:
                return False
            fact: CompilerInt4 = kernel.instruction_fact_by_id(instruction_id)
            if _value_needs_slot(func, kernel, fact.first):
                return False
            instruction_index += 1
        block_id += 1
    return True


def note_aarch64_reload_destinations(func: ParsedFunction, plan) -> None:
    """Record the spill slots the stack map rewrites after a safepoint.

    A managed value live across a safepoint is reloaded from its root into
    its spill slot once the call returns (a relocating collector may have
    moved the object).  The reload writes only the slot, so such a value
    must be read from the slot: in x19-x28 it would keep the pre-move
    address.
    """

    offsets: list[int] = []
    # Keep the public first-seen order, but do not rescan every earlier slot
    # for each safepoint's repeated reload. Only membership uses this set.
    seen: set[int] = set()
    records = getattr(plan, "packed_records", None)
    if records is not None:
        index = 0
        count = len(records.reload_scalars) // 3
        while index < count:
            # One name per type: pcc types a local once per function.
            packed: CompilerInt3 = records.reload_scalars.get3_unchecked(index)
            offset = -packed.second
            if offset not in seen:
                seen.add(offset)
                offsets.append(offset)
            index += 1
    else:
        for record in getattr(plan, "records", ()):
            for planned in record.reloads:
                offset = -planned.destination_offset
                if offset not in seen:
                    seen.add(offset)
                    offsets.append(offset)
    func.aarch64_reload_slot_offsets = offsets


def allocate_aarch64_block_registers(func: ParsedFunction) -> None:
    """Populate the indexed kernel with conservative linear-scan picks."""

    kernel = get_indexed_function_kernel(func)
    kernel.clear_value_registers()
    func.aarch64_callee_saved = []
    func.aarch64_fused_branch_values = {}
    func.aarch64_fused_select_values = {}
    func.aarch64_test_sources = {}
    func.aarch64_test_masks = {}
    func.aarch64_test_predicates = {}
    func.aarch64_folded_test_ands = {}
    func.aarch64_frameless = False
    unwind_entry = has_landing(get_indexed_function_kernel(func))
    if unwind_entry:
        # The unwinder restores no callee-saved register: save every one, use none.
        func.aarch64_callee_saved = list(_CALLEE_SAVED_POOL)
    if func.is_vararg:
        return
    function_level = function_live_intervals_enabled()
    call_results = call_result_registers_enabled() and bool(
        getattr(func, "indexed_slot_projection", False)
    )
    # The callee-saved mode needs whole-function intervals (a value that
    # survives a call almost always spans blocks) and call results.
    callee_saved = callee_saved_registers_enabled() and bool(
        getattr(func, "indexed_slot_projection", False)
    )
    if callee_saved:
        function_level = True
        call_results = True
        _plan_condition_fusions(func, kernel)
    pool_intervals: list[tuple[int, int, int, bool]] = []
    alias_pairs: list[tuple[int, int]] = []
    call_barriers: list[int] = []
    hard_barriers: list[int] = []
    first_live: dict[int, int] = {}
    # The callee-saved mode allocates phis and their inputs (the edge copies
    # move between registers and slots); the block-local modes keep both in
    # their slots.
    phi_input_ids: set[int] = set()
    # The list remains the externally visible, deterministic first-seen
    # projection. This function-local index is never used for iteration or
    # allocation order and is not cached on a reused ParsedFunction.
    reload_offsets: set[int] = set()
    if callee_saved:
        for reload_offset in func.aarch64_reload_slot_offsets:
            reload_offsets.add(reload_offset)
    block_id = 0
    while not callee_saved and block_id < len(kernel.block_names):
        phi_fact = kernel.block_phi_fact(block_id)
        phi_index = 0
        while phi_index < phi_fact.second:
            phi = kernel.phi_record(phi_fact.first + phi_index)
            incoming_index = 0
            while incoming_index < phi.fourth:
                incoming = kernel.phi_incoming(phi.third + incoming_index)
                if incoming.first >= 0:
                    phi_input_ids.add(incoming.first)
                incoming_index += 1
            phi_index += 1
        block_id += 1

    block_base: list[int] = []
    global_last_use: dict[int, int] = {}
    global_barriers: list[int] = []
    block_safe: list[bool] = []
    function_intervals: list[tuple[int, int, int]] = []
    simple_calls: set[int] | None = None
    x0_hints: list[int] = []
    cast_pairs: list[tuple[int, int]] = []
    returned_values: set[int] = set()
    precise: _PreciseCallCrossing | None = None
    if callee_saved:
        returned_values = _returned_value_ids(kernel)
    if function_level:
        (
            block_base,
            global_last_use,
            global_barriers,
            block_safe,
            call_barriers,
            hard_barriers,
            first_live,
        ) = _function_level_facts(kernel)
        if callee_saved:
            forwarding_positions = _unchanged_tail_positions(func, kernel, block_base)
            if forwarding_positions:
                call_barriers = [position for position in call_barriers
                                 if position not in forwarding_positions]
            simple_calls = _simple_call_positions(kernel, block_base, call_barriers)
            if len(kernel.block_names) <= _PRECISE_CALL_CROSSING_BLOCK_LIMIT:
                precise = _PreciseCallCrossing(kernel, block_base)
        # A fused multiply reads its inputs at the consumer, not at the mul.
        # The per-block overrides below cover instruction results; arguments
        # and phis take their intervals straight from these last uses.
        for fusion in func.aarch64_madd_fusions:
            fusion_block_id = kernel.block_id(fusion.block_name)
            if fusion_block_id < 0:
                continue
            consumer_position = block_base[fusion_block_id] + fusion.consumer_index
            for operand in (fusion.mul_lhs, fusion.mul_rhs):
                operand_id = kernel.value_id(operand)
                if operand_id < 0:
                    continue
                known = global_last_use.get(operand_id)
                if known is None or known < consumer_position:
                    global_last_use[operand_id] = consumer_position
                if precise is not None:
                    precise.note_extra_use(operand_id, consumer_position)

    for block_id in range(len(kernel.block_names)):
        block_name = kernel.block_names[block_id]
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        instruction_count = block_fact.second
        if function_level:
            block_is_safe = block_safe[block_id]
        else:
            block_is_safe = True
            instruction_index = 0
            while instruction_index < instruction_count:
                metadata: CompilerInt4 = kernel.instruction_metadata_by_id(
                    block_fact.first + instruction_index
                )
                if (
                    not 0 <= metadata.first < len(PARSED_INSTRUCTION_KINDS)
                    or metadata.first in _POOL_REJECTED_INSTRUCTION_KIND_IDS
                ):
                    block_is_safe = False
                    break
                instruction_index += 1
        if not block_is_safe:
            continue
        if callee_saved:
            _append_phi_intervals(
                kernel,
                block_id,
                block_base,
                global_last_use,
                first_live,
                hard_barriers,
                call_barriers,
                reload_offsets,
                pool_intervals,
                simple_calls,
                precise,
            )

        call_positions: list[int] = []
        if not function_level:
            instruction_index = 0
            while instruction_index < instruction_count:
                metadata: CompilerInt4 = kernel.instruction_metadata_by_id(
                    block_fact.first + instruction_index
                )
                if metadata.first == PARSED_INSTRUCTION_KIND_CALL:
                    call_positions.append(instruction_index)
                instruction_index += 1

        last_use_override_ids: list[int] = []
        last_use_override_positions: list[int] = []
        _extend_aarch64_madd_operand_liveness(
            func,
            block_id,
            block_name,
            last_use_override_ids,
            last_use_override_positions,
        )
        base = block_base[block_id] if function_level else 0
        intervals: list[tuple[int, int, int]] = []
        position = 0
        while position < instruction_count:
            instruction_id = block_fact.first + position
            instruction_fact: CompilerInt4 = kernel.instruction_fact_by_id(
                instruction_id
            )
            dest_id = instruction_fact.first
            if (dest_id < 0 or dest_id in phi_input_ids
                    or dest_id in func.aarch64_folded_test_ands):
                # A folded test ``and`` is selected into its compare's tst.
                position += 1
                continue
            dest = kernel.value_name(dest_id)
            if aarch64_madd_fusion_for_product(func, dest) is not None:
                # The product is never materialized separately, so assigning
                # it a register would only steal capacity from real values.
                position += 1
                continue
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(
                instruction_id
            )
            kind_id = metadata.first
            is_call_result = False
            if kind_id == PARSED_INSTRUCTION_KIND_CALL:
                if not call_results:
                    position += 1
                    continue
                call_id = metadata.second
                if call_id in func.aarch64_tail_call_ids:
                    # The return terminator consumes x0 directly; there is no
                    # post-call point at which to commit the result.
                    position += 1
                    continue
                call_header: CompilerInt4 = kernel.call_header(call_id)
                callee_text = kernel.call_texts[call_header.second]
                if (
                    not (call_header.third & 1)
                    and callee_text.startswith("llvm.")
                    and callee_text not in _ALLOCATED_RESULT_INTRINSICS
                ):
                    # Intrinsics are lowered inline by emitters that store
                    # their result to its slot themselves; only the generic
                    # call path and the intrinsics listed in
                    # _ALLOCATED_RESULT_INTRINSICS commit through the
                    # allocator.
                    position += 1
                    continue
                ret_header: CompilerInt4 = kernel.type_header(call_header.first)
                if not (
                    ret_header.first == TYPE_KIND_PTR
                    or (
                        ret_header.first == TYPE_KIND_INT
                        and ret_header.second in (1, 8, 16, 32, 64)
                    )
                ):
                    position += 1
                    continue
                value_type_id = call_header.first
                is_call_result = True
            if is_call_result:
                pass
            elif (
                kind_id == PARSED_INSTRUCTION_KIND_LOAD
                or kind_id == PARSED_INSTRUCTION_KIND_LOAD_ATOMIC
                or kind_id == PARSED_INSTRUCTION_KIND_BINOP
                or kind_id == PARSED_INSTRUCTION_KIND_ICMP
                or kind_id == PARSED_INSTRUCTION_KIND_CAST
                or kind_id == PARSED_INSTRUCTION_KIND_SELECT
            ):
                value_type_id = _candidate_indexed_definition_type_id(
                    kernel,
                    kind_id,
                    metadata.second,
                    dest_id,
                )
            elif kind_id == PARSED_INSTRUCTION_KIND_EXTRACTVALUE:
                projection: CompilerInt4 = aarch64_cmpxchg_scalar_projection(
                    func, block_id, position - 1,
                )
                value_type_id = projection.second if projection.first == dest_id else -1
            elif kind_id == PARSED_INSTRUCTION_KIND_ALLOCA:
                value_type_id = -1
            elif kind_id == PARSED_INSTRUCTION_KIND_GEP:
                gep_span: CompilerInt4 = kernel.gep_span(
                    kernel.instruction_payload_id_by_id(instruction_id)
                )
                gep_type_is_scalar = False
                if type(kernel) is IndexedFunctionKernel:
                    gep_type_scalar_id = gep_span.second
                    gep_type_is_scalar = _scalar_window_is_complete(
                        kernel.type_scalars, gep_type_scalar_id, 12, 0
                    )
                    if gep_type_is_scalar:
                        gep_type_scalar = kernel.type_scalars.get_unchecked(
                            gep_type_scalar_id * 12 + 0
                        )
                    else:
                        gep_type: CompilerInt4 = kernel.type_header(gep_type_scalar_id)
                else:
                    gep_type: CompilerInt4 = kernel.type_header(gep_span.second)
                value_type_id = (
                    gep_span.second
                    if (gep_type_scalar if gep_type_is_scalar else gep_type.first) == TYPE_KIND_PTR
                    else -1
                )
            else:
                data = kernel.instruction_data(block_id, position)
                value_type = _candidate_definition_type(func, kind_id, data)
                value_type_id = (
                    -1 if value_type is None else kernel.intern_type(value_type)
                )
            if value_type_id < 0:
                position += 1
                continue
            recorded_type_id = kernel.value_type_id(dest_id)
            if recorded_type_id < 0 or not _register_type_ids_match(
                kernel,
                recorded_type_id,
                value_type_id,
            ):
                position += 1
                continue
            if kernel.value_slot_offset(dest_id) < 0:
                # Allocation is only an optional projection.  Never create a
                # register-only value: every candidate must retain the
                # preassigned slot needed by pressure/type fallback paths.
                position += 1
                continue
            if kernel.value_slot_offset(dest_id) in reload_offsets:
                # A safepoint reload rewrites this slot; see
                # ``note_aarch64_reload_destinations``.
                position += 1
                continue
            # Preserve comparison/branch fusion. Other branch-only booleans
            # (select, and/or, casts) have no flags fusion and must remain
            # eligible for registers rather than an unconditional byte spill.
            value_type_header: CompilerInt4 = kernel.type_header(value_type_id)
            term_header: CompilerInt4 = kernel.terminator_header(block_id)
            if (
                value_type_header.first == TYPE_KIND_INT
                and value_type_header.second == 1
                and term_header.first == PARSED_INSTRUCTION_KIND_BR_COND
                and term_header.third == dest_id
                and (
                    not boolean_register_lowering_enabled()
                    or kind_id in (PARSED_INSTRUCTION_KIND_ICMP, PARSED_INSTRUCTION_KIND_FCMP)
                )
            ):
                position += 1
                continue
            if function_level:
                last_use = global_last_use.get(dest_id)
            else:
                last_use = kernel.last_use(block_id, dest_id)
            override_index = 0
            while override_index < len(last_use_override_ids):
                if last_use_override_ids[override_index] == dest_id:
                    override_last_use = last_use_override_positions[override_index] + base
                    if last_use is None or override_last_use > last_use:
                        last_use = override_last_use
                    break
                override_index += 1
            start = position + base
            if last_use is None or last_use < start:
                position += 1
                continue
            # A call result is defined by the call itself: the clobber it
            # represents happens before the value exists, so its barrier scan
            # starts one position later.  The interval still begins at the
            # call so no other value may hold the register across it.
            barrier_start = start + 1 if is_call_result else start
            live_start = start
            if function_level and first_live.get(dest_id, start) < start:
                # A block the value is live into is laid out before its
                # definition.  Such a value is live *before* the position its
                # interval would start at, which the scan's register donation
                # at an interval boundary does not model; keep it in its slot.
                position += 1
                continue
            if callee_saved:
                # Nothing survives an unclassified instruction.  A call (or a
                # use as a call operand, which ends at the call) only rules
                # out the caller-saved pool.
                if _interval_touches_call(barrier_start, last_use, hard_barriers):
                    position += 1
                    continue
                needs = _call_crossing_needs_callee_saved(
                    precise, dest_id, barrier_start, last_use, call_barriers, simple_calls,
                )
                pool_intervals.append((live_start, last_use, dest_id, needs))
                if not needs and (is_call_result or dest_id in returned_values):
                    # A call result arrives in x0 and a returned value
                    # leaves in it: holding them there removes the copy.
                    x0_hints.append(dest_id)
                if kind_id == PARSED_INSTRUCTION_KIND_CAST:
                    cast_record: CompilerInt4 = kernel.instruction_record(
                        metadata.second
                    )
                    if cast_record.third >= 0 and _is_noop_word_cast(
                        kernel, cast_record
                    ):
                        alias_pairs.append((dest_id, cast_record.third))
                    elif cast_record.third >= 0:
                        narrow_zext = False
                        if kernel.call_texts[cast_record.first] == "zext":
                            cast_type: CompilerInt4 = kernel.type_header(cast_record.fourth)
                            narrow_zext = (
                                cast_type.second == 64
                                and defined_by_narrow_load(kernel, cast_record.third)
                            )
                        if narrow_zext:
                            # The load already zeroed the upper bits: the zext
                            # holds its source's 64-bit register bits, so the two
                            # share one register even while both are live.
                            alias_pairs.append((dest_id, cast_record.third))
                        else:
                            # Other casts read their operand before writing the
                            # result, so a source that dies here may share the
                            # register (sext, zext, trunc); the merge checks the
                            # intervals are disjoint.
                            cast_pairs.append((dest_id, cast_record.third))
                elif kind_id == PARSED_INSTRUCTION_KIND_GEP:
                    zero_base: CompilerInt2 = zero_byte_gep_base(kernel, metadata.second)
                    if zero_base.first >= 0 and zero_base.second >= 0:
                        alias_pairs.append((dest_id, zero_base.second))
            elif function_level:
                if _interval_touches_call(barrier_start, last_use, global_barriers):
                    position += 1
                    continue
                function_intervals.append((live_start, last_use, dest_id))
            else:
                if _interval_touches_call(
                    position + 1 if is_call_result else position,
                    last_use,
                    call_positions,
                ):
                    position += 1
                    continue
                intervals.append((position, last_use, dest_id))
            position += 1

        if not function_level:
            _linear_scan_assign(kernel, intervals)

    if callee_saved:
        fixed_registers: dict[int, int] = {}
        _append_argument_intervals(
            func, kernel, phi_input_ids, global_last_use, hard_barriers,
            call_barriers, reload_offsets, pool_intervals, fixed_registers,
            simple_calls, precise,
        )
        for hinted in x0_hints:
            if hinted not in fixed_registers:
                fixed_registers[hinted] = 0
        # All reload membership consumers are finished before alias grouping.
        reload_offsets.clear()
        coalesce_pairs = _phi_coalescing_pairs(kernel)
        coalesce_pairs.extend(cast_pairs)
        group_intervals, group_members = _merge_alias_groups(
            pool_intervals, alias_pairs, coalesce_pairs
        )
        # A group that must survive a call keeps x19-x28 for all members.
        fixed_roots: dict[int, int] = {}
        for _start, _end, root, needs in group_intervals:
            if needs:
                continue
            for member in group_members[root]:
                if member in fixed_registers:
                    fixed_roots[root] = fixed_registers[member]
        _linear_scan_assign_pools(kernel, group_intervals, fixed_roots,
                                  () if unwind_entry else _CALLEE_SAVED_POOL)
        used_registers = _publish_group_registers(
            kernel, group_intervals, group_members
        )
        if not unwind_entry:
            func.aarch64_callee_saved = used_registers
    elif function_level:
        _linear_scan_assign(kernel, function_intervals)

    # Stack slots were assigned before this target combine was planned.  When
    # an extended operand did not win a register, retain the plan only if no
    # intervening definition reuses/overlaps that operand's spill slot.
    func.aarch64_madd_fusions = [
        fusion
        for fusion in func.aarch64_madd_fusions
        if _aarch64_madd_fusion_storage_is_safe(func, fusion)
    ]
    if callee_saved:
        # Decided last: a dropped madd plan above materialises its product.
        func.aarch64_frameless = _is_frameless_leaf(func, kernel)


def callee_saved_area_size(func: ParsedFunction) -> int:
    """Bytes below the slot frame that hold the saved callee-saved registers.

    The area sits at ``[sp, #0]`` upward once the prologue has lowered sp by
    ``frame_size`` plus this size.  Slot offsets are x29-relative and are not
    moved, so nothing that addresses a slot changes.  (Compact unwind keeps
    describing a plain frame; nothing in pcc restores registers by unwinding.)
    """
    count = len(func.aarch64_callee_saved)
    return (count * 8 + 15) // 16 * 16


def frame_slot_sp_offset(func: ParsedFunction | None, offset: int, access_bytes: int) -> int:
    """SP-relative scaled offset of the x29-relative slot at ``-offset``, or -1.

    Between prologue and epilogue the frame is ``sp = x29 - total_frame``
    (the prologue's own sum), so a slot below the 256-byte unscaled reach of
    ``[x29, #-off]`` is one scaled ``[sp, #pos]`` access instead of an address
    computation plus an access. Only a top-level instruction may ask: call
    argument and phi-copy sequences move sp temporarily and keep x29. A
    frameless function has no slots, and a dynamic alloca moves sp.
    """
    if func is None or func.aarch64_frameless or func.aarch64_dynamic_stack:
        return -1
    if access_bytes <= 0:
        return -1
    total_frame = func.frame_size + callee_saved_area_size(func) + func.platform_frame_extra
    position = total_frame - offset
    if position < 0 or position % access_bytes != 0 or position // access_bytes > 4095:
        return -1
    return position


def _emit_callee_saved_accesses(
    func: ParsedFunction, mnemonic: str, first_index: int,
) -> list[str]:
    lines: list[str] = []
    index = first_index
    while index < len(func.aarch64_callee_saved):
        lines.append(
            emitted_memory_instruction_line(
                mnemonic,
                "x" + str(func.aarch64_callee_saved[index]),
                "sp",
                func.platform_frame_extra + index * 8,
            )
        )
        index += 1
    return lines


def emit_callee_saved_stores(func: ParsedFunction) -> list[str]:
    return _emit_callee_saved_accesses(func, "str", 0)


def emit_callee_saved_loads(func: ParsedFunction) -> list[str]:
    return _emit_callee_saved_accesses(func, "ldr", 0)


def emit_callee_saved_frame(func: ParsedFunction, load: bool) -> list[str]:
    """Fold a fixed frame's SP adjustment into its first callee-save pair.

    The frame record, slot offsets and callee-save area keep their layout.
    A single saved register uses the area's existing alignment padding for
    XZR. Restore the remaining registers before a post-indexed pair moves SP.
    STP accepts -512, but LDP's positive limit is 504 bytes.
    """
    total_frame = func.frame_size + callee_saved_area_size(func) + func.platform_frame_extra
    limit = 504 if load else 512
    if (func.aarch64_callee_saved and not func.aarch64_dynamic_stack
            and func.platform_frame_extra == 0
            and 0 < total_frame <= limit and total_frame % 16 == 0):
        first = func.aarch64_callee_saved[0]
        second = 31
        if len(func.aarch64_callee_saved) > 1:
            second = func.aarch64_callee_saved[1]
        if load:
            lines = _emit_callee_saved_accesses(func, "ldr", 2)
            lines.append(emitted_frame_pair_line(True, first, second, total_frame))
            return lines
        lines = [emitted_frame_pair_line(False, first, second, total_frame)]
        lines.extend(_emit_callee_saved_accesses(func, "str", 2))
        return lines
    if load:
        return emit_callee_saved_loads(func) + emit_stack_adjust(total_frame)
    return emit_stack_adjust(-total_frame) + emit_callee_saved_stores(func)


def allocated_scalar_register_indexed(
    kernel: IndexedFunctionKernel, value_id: int, type_id: int,
) -> int:
    """Return a type-checked existing scalar assignment, without projecting IR."""
    if value_id < 0 or kernel.alloca_offset(value_id) >= 0:
        return -1
    header: CompilerInt4 = kernel.type_header(type_id)
    if header.first != TYPE_KIND_PTR and not (
        header.first == TYPE_KIND_INT and header.second in (1, 8, 16, 32, 64)
    ):
        return -1
    register_index = kernel.value_register(value_id)
    if register_index is None or register_index not in _ASSIGNABLE_REGISTERS:
        return -1
    recorded_type_id = kernel.value_type_id(value_id)
    if recorded_type_id < 0 or not _register_type_ids_match(kernel, recorded_type_id, type_id):
        return -1
    return register_index


def allocated_register_name(
    func: ParsedFunction, value_name: str, value_type: TypeDesc
) -> str | None:
    """Return the width-correct register alias for a proven assignment."""

    if not _is_scalar_register_type(value_type):
        return None
    kernel = get_indexed_function_kernel(func)
    value_id = kernel.value_id(value_name)
    register_index = (
        None if value_id < 0 else kernel.value_register(value_id)
    )
    if register_index is None or register_index not in _ASSIGNABLE_REGISTERS:
        return None
    recorded_type_id = kernel.value_type_id(value_id)
    expected_type_id = kernel.intern_type(value_type)
    if recorded_type_id < 0 or not _register_type_ids_match(
        kernel,
        recorded_type_id,
        expected_type_id,
    ):
        return None
    prefix = "x" if value_type.is_ptr or value_type.width > 32 else "w"
    return f"{prefix}{register_index}"


def commit_allocated_scalar_result(
    func: ParsedFunction,
    value_name: str,
    value_type: TypeDesc,
    source_reg: str,
) -> list[str] | None:
    """Move a result into its assigned register, or request slot fallback."""

    dest_reg = allocated_register_name(func, value_name, value_type)
    if dest_reg is None:
        return None
    if value_type.is_int and value_type.width <= 16:
        # Mirror the pre-existing slot round trip: i1/i8 use a byte slot and
        # i16 a halfword slot.  Wider sub-i32 values already use a word slot.
        mask = 0xFF if value_type.width <= 8 else 0xFFFF
        return [emitted_scalar_immediate_line("and", dest_reg, source_reg, mask, radix=16)]
    if dest_reg == source_reg:
        return []
    return [emitted_move_register_line(dest_reg, source_reg)]


def commit_allocated_scalar_result_indexed(
    func: ParsedFunction,
    value_id: int,
    type_id: int,
    source_reg: str,
) -> list[str] | None:
    kernel = get_indexed_function_kernel(func)
    register_index = kernel.value_register(value_id)
    if register_index is None or register_index not in _ASSIGNABLE_REGISTERS:
        return None
    recorded_type_id = kernel.value_type_id(value_id)
    if recorded_type_id < 0 or not _register_type_ids_match(
        kernel,
        recorded_type_id,
        type_id,
    ):
        return None
    dest_reg = reg_name_indexed(kernel, type_id, register_index)
    type_header: CompilerInt4 = kernel.type_header(type_id)
    if type_header.first == TYPE_KIND_INT and type_header.second <= 16:
        mask = 0xFF if type_header.second <= 8 else 0xFFFF
        return [emitted_scalar_immediate_line("and", dest_reg, source_reg, mask, radix=16)]
    if dest_reg == source_reg:
        return []
    return [emitted_move_register_line(dest_reg, source_reg)]


__all__ = [
    "aarch64_cmpxchg_scalar_projection",
    "allocate_aarch64_block_registers",
    "call_result_registers_enabled",
    "allocated_scalar_register_indexed",
    "allocated_register_name",
    "commit_allocated_scalar_result",
    "commit_allocated_scalar_result_indexed",
]
