from __future__ import annotations

"""Opt-in x64 typed machine IR/register planning experiment.

One per-function allocation owner. The target-neutral indexed kernel remains
the source of virtual IDs and immutable payloads; no reconstructed whole
module instruction graph is required. Pinned root/reload/alloca homes are
not allocatable registers. Machine constraints are explicit, not inferred
from post-selection text. Unsupported functions use the whole legacy path.

Explicit host-compiler x64 Linux application mode only; native pcc1
allocator execution and default Bootstrap routes remain unqualified/OFF.
"""

from .self_backend_ir import (
    ParsedFunction,
    PARSED_INSTRUCTION_KIND_ALLOCA as ALLOCA,
    PARSED_INSTRUCTION_KIND_ATOMICRMW as ATOMICRMW,
    PARSED_INSTRUCTION_KIND_BINOP as BINOP,
    PARSED_INSTRUCTION_KIND_CALL as CALL,
    PARSED_INSTRUCTION_KIND_CMPXCHG as CMPXCHG,
    PARSED_INSTRUCTION_KIND_EXTRACTVALUE as EXTRACTVALUE,
    _interned_operands,
    PARSED_INSTRUCTION_KIND_CAST as CAST,
    PARSED_INSTRUCTION_KIND_FBINOP as FBINOP,
    PARSED_INSTRUCTION_KIND_FCMP as FCMP,
    PARSED_INSTRUCTION_KIND_FENCE as FENCE,
    PARSED_INSTRUCTION_KIND_FNEG as FNEG,
    PARSED_INSTRUCTION_KIND_FREEZE as FREEZE,
    PARSED_INSTRUCTION_KIND_GEP as GEP,
    PARSED_INSTRUCTION_KIND_ICMP as ICMP,
    PARSED_INSTRUCTION_KIND_INSERTVALUE as INSERTVALUE,
    PARSED_INSTRUCTION_KIND_LOAD as LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC as LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_SELECT as SELECT,
    PARSED_INSTRUCTION_KIND_STORE as STORE,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC as STORE_ATOMIC,
    PARSED_INSTRUCTION_KIND_SYSCALL6 as SYSCALL6,
    PARSED_INSTRUCTION_KIND_BR as BR,
    PARSED_INSTRUCTION_KIND_BR_COND as BR_COND,
    PARSED_INSTRUCTION_KIND_RET as RET,
    PARSED_INSTRUCTION_KIND_RET_VOID as RET_VOID,
    PARSED_INSTRUCTION_KIND_SWITCH as SWITCH,
    PARSED_INSTRUCTION_KIND_UNREACHABLE as UNREACHABLE,
)
from .self_backend_kernel import (
    IndexedFunctionKernel,
    TYPE_KIND_ARRAY, TYPE_KIND_FP, TYPE_KIND_INT, TYPE_KIND_PTR, TYPE_KIND_VOID, TYPE_KIND_STRUCT,
    get_indexed_function_kernel,
)
from .self_backend_precise_stackmaps import FunctionStackMapPlan
from .self_backend_sysv_aggregates import _classify, classes
from .self_backend_value_arena import CompilerInt2, CompilerInt4
from .self_backend_x86_dynamic_stack import has_checked_dynamic_stack
from .self_backend_x86_mir_select import EMPTY_SELECTION, X86MIRSelection, select_x86_operands
from .x86_64_register_copies import _REG_BASE

from bisect import bisect_right

# Physical x86 register IDs. rsp/rbp are fixed frame registers; r10/r11
# belong exclusively to lowering scratch and edge-cycle resolution.
class X86MIRABI:
    """The register contract of one platform's calls."""
    __slots__ = ("windows", "triple", "argument_registers", "caller_registers",
                 "saved_registers", "registers", "caller_mask")

    def __init__(self, windows: bool, triple: str, argument_registers: tuple[int, ...],
                 caller_registers: tuple[int, ...], saved_registers: tuple[int, ...]) -> None:
        self.windows = windows
        self.triple = triple
        self.argument_registers = argument_registers
        self.caller_registers = caller_registers
        self.saved_registers = saved_registers
        self.registers = caller_registers + saved_registers
        self.caller_mask = sum(1 << register for register in caller_registers)


SYSV_ABI = X86MIRABI(False, "x86_64-unknown-linux-gnu", (7, 6, 2, 1, 8, 9),
                     (0, 1, 2, 6, 7, 8, 9), (3, 12, 13, 14, 15))
WIN64_ABI = X86MIRABI(True, "x86_64-pc-windows-msvc", (1, 2, 8, 9),
                      (0, 1, 2, 8, 9), (3, 6, 7, 12, 13, 14, 15))
ALL_REGISTER_MASK = sum(1 << register for register in SYSV_ABI.registers)

_OPERATIONS = (
    ALLOCA, ATOMICRMW, BINOP, CALL, CAST, CMPXCHG, EXTRACTVALUE, FBINOP, FCMP, FENCE, FNEG, FREEZE, GEP, ICMP,
    INSERTVALUE, LOAD, LOAD_ATOMIC, SELECT, STORE, STORE_ATOMIC, SYSCALL6,
)
# Where the operands of an atomic access name the type in memory.
_ATOMIC_TYPE_FIELDS = {LOAD_ATOMIC: 1, STORE_ATOMIC: 0, ATOMICRMW: 4, CMPXCHG: 4}
_THREAD_LOCAL_ADDRESS = ("llvm.threadlocal.address", "llvm.threadlocal.address.p0")
# The raw system call reads RAX, RDI, RSI, RDX, R10, R8 and R9 and writes RAX,
# RCX and R11. R10 is not allocatable; its operand travels in RCX until then.
_SYSCALL_OPERANDS = (0, 7, 6, 2, 1, 8, 9)
# Two operands, the value in the accumulator, signed overflow in the flags.
_SIGNED_OVERFLOW = {
    "llvm.sadd.with.overflow.i32": "add", "llvm.sadd.with.overflow.i64": "add",
    "llvm.ssub.with.overflow.i32": "sub", "llvm.ssub.with.overflow.i64": "sub",
    "llvm.smul.with.overflow.i32": "imul", "llvm.smul.with.overflow.i64": "imul",
}
# Computed in place on a floating number; every other intrinsic of one calls a
# function or takes a loop.
VECTOR_CALLS = (
    "llvm.fabs.f32", "llvm.fabs.f64", "llvm.copysign.f32", "llvm.copysign.f64", "llvm.sqrt.f32", "llvm.sqrt.f64",
)
_TERMINATORS = (BR, BR_COND, RET, RET_VOID, SWITCH, UNREACHABLE)


class X86MIRValue:
    """Private typed machine record, immutable under its function owner.

    An addressable value is an address of the frame: of the alloca ``place``,
    ``displacement`` bytes in. The instructions that use one compute it, so it
    has neither a register nor a home."""
    __slots__ = ('value_id', 'type_id', 'width', 'pointer', 'home', 'addressable', 'used', 'place', 'displacement')

    def __init__(self, value_id: int, type_id: int, width: int, pointer: bool, home: int, addressable: bool, used: bool,
                 place: int = -1, displacement: int = 0) -> None:
        self.value_id = value_id
        self.type_id = type_id
        self.width = width
        self.pointer = pointer
        self.home = home
        self.addressable = addressable
        self.used = used
        self.place = place
        self.displacement = displacement


class X86MIRInstruction:
    """Private typed machine record, immutable under its function owner."""
    __slots__ = ('instruction_id', 'kind', 'result', 'inputs', 'clobbers', 'fixed_operands', 'fixed_result', 'local_fixed_clobber', 'volatile', 'hints')

    def __init__(self, instruction_id: int, kind: int, result: int, inputs: tuple[int, ...], clobbers: int, fixed_operands: tuple[int, ...], fixed_result: int, local_fixed_clobber: bool, volatile: bool, hints: tuple[tuple[int, int], ...] = ()) -> None:
        self.instruction_id = instruction_id
        self.kind = kind
        self.result = result
        self.inputs = inputs
        self.clobbers = clobbers
        self.fixed_operands = fixed_operands
        self.fixed_result = fixed_result
        self.local_fixed_clobber = local_fixed_clobber
        self.volatile = volatile
        # (value ID, register) pairs the machine instruction moves anyway.
        self.hints = hints


class X86MIRExit:
    """An inline error edge: the block leaves for ``target`` right after the
    instruction at ``position`` when that instruction's result ``condition``
    is true. The target has no phi."""
    __slots__ = ('position', 'condition', 'target', 'edge_id')

    def __init__(self, position: int, condition: int, target: int, edge_id: int) -> None:
        self.position = position
        self.condition = condition
        self.target = target
        self.edge_id = edge_id


class X86MIRBlock:
    """Private typed machine record, immutable under its function owner."""
    __slots__ = ('block_id', 'instructions', 'phi_defs', 'terminator_kind', 'terminator_inputs', 'successors', 'exits')

    def __init__(self, block_id: int, instructions: tuple[X86MIRInstruction, ...], phi_defs: tuple[int, ...], terminator_kind: int, terminator_inputs: tuple[int, ...], successors: tuple[int, ...], exits: tuple[X86MIRExit, ...] = ()) -> None:
        self.block_id = block_id
        self.instructions = instructions
        self.phi_defs = phi_defs
        self.terminator_kind = terminator_kind
        self.terminator_inputs = terminator_inputs
        self.successors = successors
        # In the order of their positions.
        self.exits = exits


class X86MIRFunction:
    """Private typed machine record, immutable under its function owner."""
    __slots__ = ('values', 'blocks', 'arguments', 'edge_uses', 'edge_copies', 'pinned', 'pair_extracts', 'pair_values', 'root_offsets', 'selection', 'returned', 'abi')

    def __init__(self, values: tuple[X86MIRValue, ...], blocks: tuple[X86MIRBlock, ...], arguments: tuple[int, ...], edge_uses: dict[tuple[int, int], tuple[int, ...]], edge_copies: dict[tuple[int, int], tuple[tuple[int, int, int], ...]], pinned: tuple[int, ...], pair_extracts: dict[int, tuple[int, int, str]], pair_values: tuple[int, ...], root_offsets: tuple[int, ...], selection: X86MIRSelection = EMPTY_SELECTION, returned: tuple[int, ...] = (), abi: X86MIRABI = SYSV_ABI) -> None:
        self.values = values
        self.blocks = blocks
        self.arguments = arguments
        self.edge_uses = edge_uses
        self.edge_copies = edge_copies
        self.pinned = pinned
        self.pair_extracts = pair_extracts
        self.pair_values = pair_values
        self.root_offsets = root_offsets
        self.selection = selection
        # Values some block returns: RAX is their natural register.
        self.returned = returned
        self.abi = abi


class X86MIRAllocation:
    """Private typed machine record, immutable under its function owner."""
    __slots__ = ('registers', 'live_in', 'live_out', 'saved', 'instruction_live_after', 'block_body_live', 'exit_live', 'apart')

    def __init__(self, registers: tuple[int, ...], live_in: tuple[int, ...], live_out: tuple[int, ...], saved: tuple[int, ...], instruction_live_after: tuple[tuple[int | None, ...], ...], block_body_live: tuple[int, ...], exit_live: tuple[tuple[int, ...], ...] = (), apart: tuple[tuple[int, int], ...] | None = ()) -> None:
        self.registers = registers
        self.live_in = live_in
        self.live_out = live_out
        self.saved = saved
        self.instruction_live_after = instruction_live_after
        self.block_body_live = block_body_live
        # What is live after each exit of a block that is not taken.
        self.exit_live = exit_live
        # (value, number of the new home) of the spilled values that cannot stay in their own.
        self.apart = apart


def _scalar_width(kernel: IndexedFunctionKernel, type_id: int) -> int:
    if type_id < 0:
        return -1
    header: CompilerInt4 = kernel.type_header(type_id)
    if header.first == TYPE_KIND_PTR:
        return 8
    if header.first == TYPE_KIND_FP and header.second in (32, 64):
        return header.second // 8
    if header.first == TYPE_KIND_VOID:
        return 0
    if header.first == TYPE_KIND_INT and header.second in (1, 8, 16, 32, 64):
        return max(1, header.second // 8)
    return -1


def _record_size(type_desc) -> int:
    """How many bytes a struct or an array takes that a function can hold as
    whole words of its frame; 0 for every other type."""
    size = type_desc.slot_size
    if (not (type_desc.is_struct or type_desc.is_array) or not 8 <= size <= 64 or size % 8
            or type_desc.align > 8 or type_desc.contains_storage_only_float):
        return 0
    return size if _classify(type_desc, 0, ["none"] * (size // 8)) else 0


def _argument_registers(types, abi: X86MIRABI, first: int) -> tuple[int, ...]:
    """The general register that each argument travels in, or -1. A record
    takes as many as it has words, and is in memory all the same."""
    from .self_backend_x86_64_linux import _iter_arg_locations
    locations, _size, _vectors = _iter_arg_locations(types, gp_index=first)
    return tuple(_REG_BASE.get(str(payload), -1) if kind == "reg" else -1 for kind, payload in locations)


def _root_home_offsets(plan: FunctionStackMapPlan) -> set[int]:
    offsets: set[int] = set()
    if plan.packed_records is not None:
        packed = plan.packed_records
        for index in range(len(packed.location_scalars) // 2):
            packed_location = packed.location_scalars.get2_unchecked(index)
            offsets.add(-packed_location.first)
        for index in range(len(packed.reload_scalars) // 3):
            packed_reload = packed.reload_scalars.get3_unchecked(index)
            offsets.add(-packed_reload.first)
            offsets.add(-packed_reload.second)
    else:
        for record in plan.records:
            for location in record.locations:
                offsets.add(-location.offset)
            for reload in record.reloads:
                offsets.add(-reload.source_offset)
                offsets.add(-reload.destination_offset)
    return offsets


def _join_ranges(ranges: list[tuple[int, int]]) -> tuple[list[int], list[int]]:
    """The starts and the ends of the bytes in ``ranges``, in order and with
    overlapping and touching ranges joined, for ``_overlaps``."""
    starts: list[int] = []
    ends: list[int] = []
    for begin, end in sorted(ranges):
        if ends and begin <= ends[-1]:
            ends[-1] = max(ends[-1], end)
        else:
            starts.append(begin)
            ends.append(end)
    return starts, ends


def _overlaps(low: int, high: int, starts: list[int], ends: list[int]) -> bool:
    """Whether a byte from ``low`` up to ``high`` is in the joined ranges: the
    first range that ends above ``low`` tells (pcc/proof/joined_ranges.py)."""
    index = bisect_right(ends, low)
    return index < len(ends) and starts[index] < high


def _machine_constraints(kernel: IndexedFunctionKernel, metadata: CompilerInt4, abi: X86MIRABI):
    kind = metadata.first
    if kind == CALL:
        if metadata.second < 0:
            return None
        header: CompilerInt4 = kernel.call_header(metadata.second)
        span: CompilerInt4 = kernel.call_span(metadata.second)
        callee = kernel.call_texts[header.second]
        # Intrinsics and aggregate/variadic ABI forms require an explicit
        # typed machine instruction. Never silently mix allocators.
        if header.third & 2:
            return None
        indirect = header.third & 1
        if not indirect and callee in _THREAD_LOCAL_ADDRESS and span.first == 1:
            return 0, (), -1, False
        if not indirect and callee.startswith("llvm.trap") and span.first==0:
            return 0, (), -1, False
        if not indirect and callee.startswith("llvm.memset.") and span.first==4:
            # Inline loop/constant fill use fixed RCX and AL/RAX; no
            # ordinary ABI call. Conservatively constrain all operands.
            return (1<<0)|(1<<1), (), -1, True
        if not indirect and callee in _SIGNED_OVERFLOW:
            return 1 << 0, (), -1, True
        if not indirect and callee.startswith("llvm."):
            return (0, (), -1, False) if callee in VECTOR_CALLS and not abi.windows else None
        special = False
        indirect_result = 0
        result_register = 0 if _scalar_width(kernel, header.first) else -1
        type_header = kernel.type_header(header.first)
        if type_header.first in (TYPE_KIND_FP, TYPE_KIND_STRUCT, TYPE_KIND_ARRAY):
            returned = kernel.type_desc(header.first)
            if abi.windows or _scalar_width(kernel, header.first) < 0 and not _record_size(returned):
                return None
            special = True
            result_register = -1
            indirect_result = 1 if not returned.is_fp and not classes(returned) else 0
        elif _scalar_width(kernel, header.first) < 0:
            return None
        for index in range(span.first):
            argument = kernel.call_arg(header.fourth + index)
            if argument.fourth or argument.first < 0:
                return None
            type_header = kernel.type_header(argument.first)
            if type_header.first in (TYPE_KIND_FP, TYPE_KIND_STRUCT, TYPE_KIND_ARRAY):
                if abi.windows or (_scalar_width(kernel, argument.first) < 0
                                   and not _record_size(kernel.type_desc(argument.first))):
                    return None
                special = True
            elif _scalar_width(kernel, argument.first) <= 0:
                return None
        if special:
            types = []
            for index in range(span.first):
                argument = kernel.call_arg(header.fourth + index)
                types.append(kernel.type_desc(argument.first))
            return abi.caller_mask, _argument_registers(types, abi, indirect_result), result_register, False
        fixed = tuple(abi.argument_registers[index] if index < len(abi.argument_registers) else -1
                      for index in range(span.first))
        return abi.caller_mask, fixed, result_register, False
    if kind == BINOP:
        if metadata.second < 0:
            return None
        record: CompilerInt4 = kernel.instruction_record(metadata.second)
        op = kernel.call_texts[record.first]
        if op in ("udiv", "sdiv", "urem", "srem", "umulh"):
            return (1 << 0) | (1 << 2), (), -1, True
        if op in ("shl", "lshr", "ashr") and record.fourth >= 0:
            return 1 << 1, (), -1, True
        if op not in ("add", "sub", "mul", "and", "or", "xor", "shl", "lshr", "ashr"):
            return None
    if kind == SYSCALL6:
        return None if abi.windows else (abi.caller_mask, _SYSCALL_OPERANDS, 0, False)
    if kind == CMPXCHG:
        return 1 << 0, (), -1, True
    if kind == ATOMICRMW:
        # Only the compare-exchange loop of a bitwise operation whose old
        # value is used needs the accumulator; the caller drops the rest.
        return 1 << 0, (), -1, True
    return 0, (), -1, False


def _instruction_hints(kernel: IndexedFunctionKernel, metadata: CompilerInt4, fixed: tuple[int, ...],
                       result: int, fixed_result: int, block_id: int, position: int) -> tuple:
    """The registers a call or system call reads its operands from and writes."""
    hints = []
    if metadata.first == CALL:
        header: CompilerInt4 = kernel.call_header(metadata.second)
        for index, register in enumerate(fixed):
            argument: CompilerInt4 = kernel.call_arg(header.fourth + index)
            if register >= 0 and argument.second >= 0:
                hints.append((argument.second, register))
    elif metadata.first == SYSCALL6:
        block: CompilerInt4 = kernel.block_fact(block_id)
        _name, arguments = _interned_operands(
            kernel.instruction_data_by_id(block.first + position, block_id, position))
        for name, register in zip(arguments, fixed, strict=True):
            value = kernel.value_id(name)
            if value >= 0:
                hints.append((value, register))
    if fixed_result >= 0 and result >= 0:
        hints.append((result, fixed_result))
    return tuple(hints)


def _instruction_suffixes(kernel: IndexedFunctionKernel, plan: FunctionStackMapPlan) -> set[tuple[int, int]]:
    suffixes = set()
    if plan.packed_records is not None:
        packed = plan.packed_records
        for index in range(len(packed.suffix_routes) // 3):
            route = packed.suffix_routes.get3_unchecked(index)
            suffixes.add((route.first, route.second))
    else:
        for name, position, _label in plan.instruction_suffix_labels:
            suffixes.add((kernel.block_id(name), position))
    return suffixes


def _frame_part(kernel: IndexedFunctionKernel, values: list, ins: int, block_id: int, position: int):
    """The alloca, and the constant distance into it, that a GEP yields the
    address of; None for every other GEP (pcc/proof/frame_part.py)."""
    from .self_backend_x86_64_linux import _gep_constant_byte_offset
    base = kernel.instruction_use_id(block_id, position, 0) if kernel.instruction_use_count(block_id, position) else -1
    if base < 0 or values[base].place < 0:
        return None
    _name, base_type, _pointer_type, pointer, indices = _interned_operands(
        kernel.instruction_data_by_id(ins, block_id, position))
    if kernel.value_id(pointer) != base:
        return None
    distance = _gep_constant_byte_offset(base_type, indices)
    if distance is None:
        return None
    place = values[base].place
    distance += values[base].displacement
    place_span = kernel.type_span(kernel.alloca_type_id(place))
    if not 0 <= distance < place_span.third:
        return None
    return place, distance


def _pair_operation(kernel: IndexedFunctionKernel, metadata: CompilerInt4, ins: int, block_id: int, position: int):
    """The pair an instruction yields in RAX and FLAGS, the type of its value
    and the condition its flag stands for; None for every other instruction."""
    if metadata.first == CMPXCHG:
        data = _interned_operands(kernel.instruction_data_by_id(ins, block_id, position))
        return data[1], data[4], "e"
    if metadata.first == CALL and metadata.second >= 0:
        header: CompilerInt4 = kernel.call_header(metadata.second)
        if not header.third & 1 and kernel.call_texts[header.second] in _SIGNED_OVERFLOW:
            data = _interned_operands(kernel.instruction_data_by_id(ins, block_id, position))
            return data[1], data[4][0][0], "o"
    return None


def _ephemeral_pairs(kernel: IndexedFunctionKernel, plan: FunctionStackMapPlan):
    """Only immediate scalar extracts from the pair of a CMPXCHG or of a
    signed operation with its overflow.

    The value stays in RAX and the flag in FLAGS. No aggregate home may
    escape, cross a suffix/reload, or be consumed by another operation.
    """
    suffixes=_instruction_suffixes(kernel,plan)
    pair_ids=set()
    extracts={}
    approved_uses={}
    for block_id in range(len(kernel.block_names)):
        block=kernel.block_fact(block_id)
        for position in range(block.second):
            ins=block.first+position
            described=_pair_operation(kernel,kernel.instruction_metadata_by_id(ins),ins,block_id,position)
            if described is None:continue
            pair_type,value_type,condition=described
            pair=kernel.defined_value_id(block_id,position)
            if pair<0:return None
            if (not pair_type.is_struct or len(pair_type.fields)!=2
                    or pair_type.fields[0].describe()!=value_type.describe()
                    or not pair_type.fields[1].is_int or pair_type.fields[1].width!=1
                    or _scalar_width(kernel,kernel.intern_type(value_type)) not in (1,2,4,8)
                    or (block_id,position) in suffixes):
                return None
            pair_ids.add(pair)
            next_pos=position+1
            prior=-1
            while next_pos<block.second:
                next_ins=block.first+next_pos
                next_meta=kernel.instruction_metadata_by_id(next_ins)
                if next_meta.first!=EXTRACTVALUE:break
                projection=_interned_operands(kernel.instruction_data_by_id(next_ins,block_id,next_pos))
                _result,_aggregate,source,indices,result_type,_offset=projection
                if kernel.value_id(source)!=pair:break
                if len(indices)!=1 or indices[0] not in (0,1) or indices[0]<=prior:
                    return None
                component=indices[0]
                if result_type.describe()!=pair_type.fields[component].describe() or (block_id,next_pos) in suffixes:
                    return None
                extracts[next_ins]=(pair,component,condition)
                approved_uses[pair]=approved_uses.get(pair,0)+1
                prior=component
                next_pos+=1
    if not pair_ids:return pair_ids,extracts
    actual_uses={}
    for block_id in range(len(kernel.block_names)):
        phi_fact=kernel.block_phi_fact(block_id)
        for index in range(phi_fact.second):
            phi=kernel.phi_record(phi_fact.first+index)
            for j in range(phi.fourth):
                incoming_pair: CompilerInt2 = kernel.phi_incoming(phi.third+j)
                if incoming_pair.first in pair_ids:return None
        block=kernel.block_fact(block_id)
        for position in range(block.second):
            for index in range(kernel.instruction_use_count(block_id,position)):
                value=kernel.instruction_use_id(block_id,position,index)
                if value in pair_ids:
                    if block.first+position not in extracts:return None
                    actual_uses[value]=actual_uses.get(value,0)+1
        for index in range(kernel.terminator_use_count(block_id)):
            if kernel.terminator_use_id(block_id,index) in pair_ids:return None
    if actual_uses!=approved_uses:return None
    return pair_ids,extracts


def _block_exits(kernel: IndexedFunctionKernel, block_id: int, operations) -> tuple[X86MIRExit, ...] | None:
    span: CompilerInt2 = kernel.inline_error_edge_span(block_id)
    exits: list[X86MIRExit] = []
    for offset in range(span.second):
        edge_id = span.first + offset
        position = kernel.inline_error_edge_trigger(edge_id)
        condition = kernel.inline_error_edge_condition(edge_id)
        # The kernel puts an edge right after the definition of its condition.
        if not 0 <= position < len(operations) or operations[position].result != condition:
            return None
        exits.append(X86MIRExit(position, condition, kernel.inline_error_edge_target(edge_id), edge_id))
    return tuple(exits)


def build_x86_mir(func: ParsedFunction, plan: FunctionStackMapPlan,
                  abi: X86MIRABI = SYSV_ABI) -> X86MIRFunction | None:
    """Admit the complete function, or no machine IR at all."""
    kernel = get_indexed_function_kernel(func)
    record = 0 if abi.windows else _record_size(func.ret_type)
    if (type(func) is not ParsedFunction or type(kernel) is not IndexedFunctionKernel
            or type(plan) is not FunctionStackMapPlan
            or func.is_vararg or func.hidden_sret_slot is not None and not record
            or func.name == "_start" or func.indexed_slot_projection
            or not abi.windows and has_checked_dynamic_stack(func, kernel)
            or not (record or func.ret_type.is_void or func.ret_type.is_ptr or (
                func.ret_type.is_int and func.ret_type.width in (1, 8, 16, 32, 64))
                or func.ret_type.is_fp and func.ret_type.width in (32, 64) and not abi.windows)):
        return None
    # Ordinary scalar functions have no aggregate pair result. Inspect
    # value types once; only actual struct values require the full paired
    # extraction/escape scan. Vectors and other widths fall back before any
    # CFG construction. A floating number is the bits of its width here: it
    # goes through a vector register only where it is computed. A record has
    # its home in the frame, and no register.
    typed=[]
    has_pair_candidate=False
    for value_id in range(len(kernel.value_names)):
        type_id=kernel.value_type_id(value_id)
        if type_id<0:return None
        header=kernel.type_header(type_id)
        pointer=header.first==TYPE_KIND_PTR
        if pointer:width=8
        elif header.first==TYPE_KIND_INT and header.second in (1,8,16,32,64):
            width=max(1,header.second//8)
        elif header.first==TYPE_KIND_FP and header.second in (32,64) and not abi.windows:
            width=header.second//8
        elif header.first==TYPE_KIND_STRUCT:
            width=-1;has_pair_candidate=True
        elif header.first==TYPE_KIND_ARRAY:width=-1
        else:return None
        typed.append((type_id,width,pointer))
    pair_ids=set();pair_extracts={}
    if has_pair_candidate:
        pairs=_ephemeral_pairs(kernel,plan)
        if pairs is None:return None
        pair_ids,pair_extracts=pairs
    roots = _root_home_offsets(plan)
    addressable = [(slot.offset - slot.allocated_type.slot_size, slot.offset)
                   for slot in func.alloca_slots.values()]
    starts, ends = _join_ranges(addressable + [(root - 8, root) for root in roots])
    values: list[X86MIRValue] = []
    pinned: list[int] = []
    records: set[int] = set()
    for value_id,(type_id,width,pointer) in enumerate(typed):
        if value_id in pair_ids:
            pair_layout: CompilerInt4 = kernel.type_layout(type_id)
            width=pair_layout.first
        elif width<0 and not abi.windows:
            width=_record_size(kernel.type_desc(type_id))
            records.add(value_id)
        if width <= 0:
            return None
        home = kernel.value_slot_offset(value_id)
        alloca = kernel.alloca_offset(value_id) >= 0
        used = kernel.value_is_used(value_id)
        values.append(X86MIRValue(value_id, type_id, width, pointer, home, alloca, used, value_id if alloca else -1))
        overlap=home>=width and _overlaps(home-width,home,starts,ends)
        if (value_id in pair_ids or value_id in records) and overlap:
            return None
        if value_id in pair_ids or value_id in records or alloca or home < width or overlap:
            pinned.append(value_id)
    arguments: list[int] = []
    for arg in func.args:
        value_id = kernel.value_id(arg.name)
        if value_id < 0:
            return None
        arguments.append(value_id)

    suffixes = _instruction_suffixes(kernel, plan)
    absorbed: set[int] = set()
    # Values with a home that something besides the code of this function reads.
    observed = set(pinned)
    blocks: list[X86MIRBlock] = []
    edge_uses: dict[tuple[int, int], tuple[int, ...]] = {}
    pending_edges: dict[tuple[int, int], list[int]] = {}
    pending_copies: dict[tuple[int,int],list[tuple[int,int,int]]] = {}
    block_count = len(kernel.block_names)
    for block_id in range(block_count):
        phi_fact = kernel.block_phi_fact(block_id)
        phi_defs: list[int] = []
        for phi_index in range(phi_fact.second):
            phi: CompilerInt4 = kernel.phi_record(phi_fact.first + phi_index)
            if phi.first < 0 or _scalar_width(kernel, phi.second) <= 0:
                return None
            phi_defs.append(phi.first)
            seen_predecessors=set()
            for incoming_index in range(phi.fourth):
                incoming = kernel.phi_incoming(phi.third + incoming_index)
                if not 0 <= incoming.second < block_count:
                    return None
                edge = (incoming.second, block_id)
                # Legacy edge semantics select the first matching row
                # for duplicate switch/PHI predecessor entries.
                if incoming.second not in seen_predecessors:
                    seen_predecessors.add(incoming.second)
                    pending_copies.setdefault(edge,[]).append((phi.first,phi.second,incoming.first))
                if incoming.first >= 0:
                    pending_edges.setdefault(edge, []).append(incoming.first)
        block_fact: CompilerInt4 = kernel.block_fact(block_id)
        operations: list[X86MIRInstruction] = []
        for position in range(block_fact.second):
            instruction_id = block_fact.first + position
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(instruction_id)
            if metadata.first not in _OPERATIONS:
                return None
            if metadata.first==EXTRACTVALUE and instruction_id not in pair_extracts:
                if (kernel.instruction_use_count(block_id, position) != 1
                        or kernel.instruction_use_id(block_id, position, 0) not in records):
                    return None
            constraints = _machine_constraints(kernel, metadata, abi)
            if constraints is None:
                return None
            clobbers, fixed, result_reg, local = constraints
            if metadata.first in _ATOMIC_TYPE_FIELDS:
                accessed = _interned_operands(kernel.instruction_data_by_id(
                    instruction_id, block_id, position))[_ATOMIC_TYPE_FIELDS[metadata.first]]
                # No machine access is one bit wide; the slot route refuses it.
                if accessed.is_int and accessed.width < 8:
                    return None
            result = kernel.defined_value_id(block_id, position)
            if metadata.first == ATOMICRMW:
                atomic = _interned_operands(kernel.instruction_data_by_id(instruction_id, block_id, position))
                if atomic[1] in ("add", "sub", "xchg") or not (result >= 0 and kernel.value_is_used(result)):
                    clobbers, local = 0, False
            if (result not in pair_ids
                    and _pair_operation(kernel,metadata,instruction_id,block_id,position) is not None):
                return None
            if (metadata.first == GEP and result >= 0 and result not in observed
                    and (block_id, position) not in suffixes):
                part = _frame_part(kernel, values, instruction_id, block_id, position)
                if part is not None:
                    fact = values[result]
                    values[result] = X86MIRValue(
                        result, fact.type_id, fact.width, fact.pointer, -1, True, fact.used, part[0], part[1])
                    pinned.append(result)
                    absorbed.add(instruction_id)
                    operations.append(X86MIRInstruction(instruction_id, GEP, -1, (), 0, (), -1, False, False, ()))
                    continue
            inputs = tuple(kernel.instruction_use_id(block_id, position, index)
                           for index in range(kernel.instruction_use_count(block_id, position)))
            operations.append(X86MIRInstruction(
                instruction_id, metadata.first, result, inputs, clobbers,
                fixed, result_reg, local,
                kernel.instruction_is_volatile_by_id(instruction_id),
                _instruction_hints(kernel, metadata, fixed, result, result_reg, block_id, position),
            ))
        terminator = kernel.terminator_header(block_id)
        if terminator.first not in _TERMINATORS:
            return None
        term_inputs = tuple(kernel.terminator_use_id(block_id, index)
                            for index in range(kernel.terminator_use_count(block_id)))
        successors = tuple(kernel.terminator_successor_id(block_id, index)
                           for index in range(kernel.terminator_successor_count(block_id)))
        if any(not 0 <= successor < block_count for successor in successors):
            return None
        exits = _block_exits(kernel, block_id, operations)
        if exits is None:
            return None
        blocks.append(X86MIRBlock(
            block_id, tuple(operations), tuple(phi_defs), terminator.first,
            term_inputs, successors, exits,
        ))
    for pending_key, pending_values in pending_edges.items():
        if pending_key[1] not in blocks[pending_key[0]].successors:
            return None
        edge_uses[pending_key] = tuple(pending_values)
    # An exit moves nothing: a block with a phi cannot be its target.
    if any(blocks[leave.target].phi_defs for block in blocks for leave in block.exits):
        return None
    edge_copies={}
    for block in blocks:
        for successor in block.successors:
            edge=(block.block_id,successor)
            copies=pending_copies.get(edge,[])
            if len(copies)!=len(blocks[successor].phi_defs):return None
            if copies:edge_copies[edge]=tuple(copies)
    blocks, selection = select_x86_operands(
        kernel, values, blocks, edge_uses, pinned, suffixes, absorbed)
    returned = tuple(value for block in blocks if block.terminator_kind == RET
                     for value in block.terminator_inputs) if func.ret_type.is_int or func.ret_type.is_ptr else ()
    return X86MIRFunction(tuple(values), tuple(blocks), tuple(arguments), edge_uses, edge_copies, tuple(pinned), pair_extracts, tuple(sorted(pair_ids)), tuple(sorted(roots)), selection, returned, abi)


def _mask(values) -> int:
    result = 0
    for value in values:
        if value >= 0:
            result |= 1 << value
    return result


_BITS_AT_ONCE = 60


def _bits(mask: int):
    """The numbers of the set bits of ``mask``, lowest first.

    A mask is as wide as its function has values, so the wide arithmetic is
    done once for the next sixty bits and not for each bit
    (pcc/proof/mask_bits.py).
    """
    if mask < 0:
        raise ValueError("x64 MIR masks are nonnegative")
    word_mask = (1 << _BITS_AT_ONCE) - 1
    base = 0
    while mask:
        clear = (mask & -mask).bit_length() - 1
        base += clear
        mask >>= clear
        word = mask & word_mask
        while word:
            low = word & -word
            yield base + low.bit_length() - 1
            word ^= low
        mask >>= _BITS_AT_ONCE
        base += _BITS_AT_ONCE


def _liveness(mir: X86MIRFunction) -> tuple[list[int], list[int]]:
    count = len(mir.blocks)
    predecessors: list[list[int]] = [[] for _ in range(count)]
    upward: list[set[int]] = []
    defined: list[set[int]] = []
    for block in mir.blocks:
        # -1 stands for no value.
        done = {-1, *block.phi_defs}
        needed: set[int] = set()
        for operation in block.instructions:
            for value in operation.inputs:
                if value not in done:
                    needed.add(value)
            done.add(operation.result)
        for value in block.terminator_inputs:
            if value not in done:
                needed.add(value)
        upward.append(needed)
        defined.append(done)
        for successor in block.successors:
            predecessors[successor].append(block.block_id)
        for leave in block.exits:
            predecessors[leave.target].append(block.block_id)
    # Only a value that some block takes from another is ever in a live set,
    # so the other definitions need no bit.
    crossing = set().union(*upward, *mir.edge_uses.values())
    uses = [_mask(needed) for needed in upward]
    defs = [_mask(done & crossing) for done in defined]
    live_in = [0] * count
    live_out = [0] * count
    queued = [True] * count
    pending = list(range(count))
    while pending:
        block_id = pending.pop()
        queued[block_id] = False
        out = 0
        for successor in mir.blocks[block_id].successors:
            out |= live_in[successor] | _mask(mir.edge_uses.get((block_id, successor), ()))
        # What an exit needs is live up to it, not at the end of the block. A
        # value of this block that it needs is defined before it.
        left = 0
        for leave in mir.blocks[block_id].exits:
            left |= live_in[leave.target]
        entered = uses[block_id] | ((out | left) & ~defs[block_id])
        live_out[block_id] = out
        if entered == live_in[block_id]:
            continue
        live_in[block_id] = entered
        for predecessor in predecessors[block_id]:
            if not queued[predecessor]:
                queued[predecessor] = True
                pending.append(predecessor)
    return live_in, live_out


def _first_free(registers, choices: int, held: list[int], points: int) -> int:
    """The first of ``registers`` that a value held at ``points`` may have."""
    for register in registers:
        if register >= 0 and choices & (1 << register) and not held[register] & points:
            return register
    return -1


def _take_home(held: dict[int, int], home: int, points: int) -> bool:
    """Give ``home`` out at ``points``, unless another value has it at one of them.

    The signature says ``int``: pcc1 keeps the integers of a function that
    does not name one in 64 bits, and a long function has more points.
    """
    taken = held.get(home, 0)
    if taken & points:
        return False
    held[home] = taken | points
    return True


def _values_apart(mir: X86MIRFunction, registers, points_of) -> tuple[tuple[int, int], ...] | None:
    """The spilled values that need a home of their own; None if a pinned one does.

    The frame let two values share a home where the order of the source keeps
    them apart. An extension that is done by its load defines its value
    earlier, and an operand that an address or a comparison took in is read
    later. So a home is given out as a register is: no point holds two of its
    values (pcc/proof/live_points.py).
    """
    held: dict[int, int] = {}
    spilled: list[X86MIRValue] = []
    pinned = set(mir.pinned)
    pairs = set(mir.pair_values)
    for value in mir.values:
        if (registers[value.value_id] >= 0 or value.place >= 0 or value.home < value.width
                or value.value_id in pairs):
            continue
        if value.value_id not in pinned:
            spilled.append(value)
        elif not _take_home(held, value.home, points_of(value.value_id)):
            return None
    apart: list[tuple[int, int]] = []
    # The width of each new home, and its points by its number.
    widths: list[int] = []
    added: dict[int, int] = {}
    for value in spilled:
        points = points_of(value.value_id)
        if _take_home(held, value.home, points):
            continue
        number = 0
        while number < len(widths) and (widths[number] != value.width or not _take_home(added, number, points)):
            number += 1
        if number == len(widths):
            widths.append(value.width)
            _take_home(added, number, points)
        apart.append((value.value_id, number))
    return tuple(apart)


def allocate_x86_mir(mir: X86MIRFunction, *, keep_diagnostics: bool = True) -> X86MIRAllocation:
    """Color virtual SSA by actual CFG interference and machine clobbers.

    Spill decisions refer to the authoritative frame plan. No second late
    allocator may claim these registers if this path is ultimately emitted.

    Each definition and each clobbering instruction is a point, counted while
    every block is walked from its end. A value is held at the points where it
    is live or defined, and two values may share a register if no point holds
    both (pcc/proof/live_points.py). No graph of the pairs is built.
    """
    count = len(mir.values)
    pinned = set(mir.pinned)
    live_in, live_out = _liveness(mir)
    allowed = [ALL_REGISTER_MASK] * count
    weights = [0] * count
    aliases: list[list[int]] = [[] for _ in range(count)]
    hints: dict[int, list[int]] = {}
    instruction_live_after: list[list[int | None]] = [[None] * len(block.instructions) for block in mir.blocks]
    block_body_live: list[int] = []
    exit_live = [[0] * len(block.exits) for block in mir.blocks]
    # The runs of points that hold each value, and where its open run began.
    runs: list[list[tuple[int, int]]] = [[] for _ in range(count)]
    began = [0] * count
    clobbered: dict[int, list[int]] = {}
    point = 0

    # Backward edges approximate weighted hot loop ranges for ranking only;
    # correctness is entirely the exact fixed-point live sets.
    loop_depth = [0] * len(mir.blocks)
    for block in mir.blocks:
        for target in block.successors:
            if target <= block.block_id:
                for member in range(target, block.block_id + 1):
                    loop_depth[member] += 1
    live = 0
    for block in mir.blocks:
        weight = 1 << min(3 * loop_depth[block.block_id], 9)
        # A value that is live on both sides keeps its run open.
        before = live
        live = live_out[block.block_id] | _mask(block.terminator_inputs)
        for value in _bits(before & ~live):
            runs[value].append((began[value], point))
        for value in _bits(live & ~before):
            began[value] = point
        for value in set(block.terminator_inputs):
            if value >= 0:
                weights[value] += weight
        leaving = len(block.exits)
        for position in range(len(block.instructions) - 1, -1, -1):
            operation = block.instructions[position]
            if leaving and block.exits[leaving - 1].position == position:
                leaving -= 1
                leave = block.exits[leaving]
                exit_live[block.block_id][leaving] = live
                needed = live_in[leave.target] | (1 << leave.condition)
                for value in _bits(needed & ~live):
                    began[value] = point
                live |= needed
                weights[leave.condition] += weight
            inputs = operation.inputs
            dying = [value for value in inputs if value >= 0 and not live & (1 << value)]
            # Only actual pointer retirement needs the full post-operation
            # set. No death means lowering must not inspect or retain it.
            retained = keep_diagnostics
            for value in dying:
                if mir.values[value].pointer and value not in pinned:
                    retained = True
            if retained:
                instruction_live_after[block.block_id][position] = live
            dest = operation.result
            if dest >= 0:
                if live & (1 << dest):
                    runs[dest].append((began[dest], point + 1))
                    live ^= 1 << dest
                else:
                    runs[dest].append((point, point + 1))
                point += 1
                weights[dest] += weight
                # Prefer legal coalescing with a dying input, especially
                # x86's destructive two-address operations.
                for value in dying:
                    aliases[dest].append(value)
                    aliases[value].append(dest)
            if operation.clobbers:
                # A point of its own: the result may have such a register.
                clobbered.setdefault(operation.clobbers, []).append(point)
                point += 1
                if operation.local_fixed_clobber:
                    for value in (*inputs, dest):
                        if value >= 0:
                            allowed[value] &= ~operation.clobbers
            for hinted, register in operation.hints:
                hints.setdefault(hinted, []).append(register)
            for value in dying:
                began[value] = point
                live |= 1 << value
            for value in set(inputs):
                if value >= 0:
                    weights[value] += weight
        block_body_live.append(live)
        if block.phi_defs:
            # The phis are defined together, at one point.
            point += 1
            for phi in block.phi_defs:
                weights[phi] += weight
                if live & (1 << phi):
                    runs[phi].append((began[phi], point))
                    live ^= 1 << phi
                else:
                    runs[phi].append((point - 1, point))
    for value in _bits(live):
        runs[value].append((began[value], point))
    # Arguments are simultaneous entry definitions, not pre-colored ABI
    # aliases. The prologue's true parallel copies select their colors.
    for value in _bits((live_in[0] if mir.blocks else 0) | _mask(mir.arguments)):
        runs[value].append((point, point + 1))
    for index, argument in enumerate(mir.arguments):
        weights[argument] += 1
        if index < len(mir.abi.argument_registers):
            hints.setdefault(argument, []).append(mir.abi.argument_registers[index])
    # A phi and its incoming values share a register where their live ranges
    # allow it: the edge copy between them then disappears.
    for copies in mir.edge_copies.values():
        for phi, _type_id, incoming in copies:
            if incoming >= 0:
                aliases[phi].append(incoming)
                aliases[incoming].append(phi)

    # The points at which each register is taken.
    held = [0] * ALL_REGISTER_MASK.bit_length()
    for clobbers, points in clobbered.items():
        taken = _mask(points)
        for register in _bits(clobbers & ALL_REGISTER_MASK):
            held[register] |= taken
    # Of two values that weigh the same, the one with fewer points goes first:
    # it leaves more room.
    order = []
    for candidate in mir.values:
        value = candidate.value_id
        if candidate.used and value not in pinned:
            order.append((-weights[value], sum([end - begin for begin, end in runs[value]]), value))
    order.sort()
    returned = set(mir.returned)
    registers = [-1] * count

    def points_of(value: int) -> int:
        points = 0
        for begin, end in runs[value]:
            points |= ((1 << (end - begin)) - 1) << begin
        return points

    for _weight, _length, value in order:
        points = points_of(value)
        choices = allowed[value]
        # A returned value computed in RAX needs no final move.
        register = _first_free((0,), choices, held, points) if value in returned else -1
        if register < 0 and aliases[value]:
            register = _first_free([registers[alias] for alias in aliases[value]], choices, held, points)
        if register < 0 and value in hints:
            register = _first_free(hints[value], choices, held, points)
        if register < 0:
            register = _first_free(mir.abi.registers, choices, held, points)
        if register >= 0:
            registers[value] = register
            held[register] |= points
    saved = tuple(register for register in mir.abi.saved_registers if register in registers)
    return X86MIRAllocation(tuple(registers), tuple(live_in) if keep_diagnostics else (), tuple(live_out), saved,
                            tuple(tuple(row) for row in instruction_live_after),
                            tuple(block_body_live),
                            tuple(tuple(row) for row in exit_live),
                            _values_apart(mir, registers, points_of))
