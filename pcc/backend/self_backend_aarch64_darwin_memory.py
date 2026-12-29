from __future__ import annotations

from . import BackendUnavailable
from .self_backend_analysis import value_has_uses
from .self_backend_aarch64_darwin_abi import aggregate_fits_reg_abi, reg_name
from .self_backend_aarch64_darwin_abi import reg_name_indexed
from .self_backend_aarch64_darwin_mem import (
    emitted_atomic_instruction_line,
    emitted_scalar_register_line,
    emitted_scalar_immediate_line,
    emitted_branch_line,
    emitted_compare_immediate_line,
    emitted_compare_register_line,
    emitted_cset_line,
    emitted_fixed_instruction_line,
    emitted_memory_instruction_line,
    emitted_move_register_line,
    emitted_register_offset_memory_line,
    emitted_page_line,
    emitted_pageoff_memory_line,
    mem_load_op,
    mem_store_op,
)
from .self_backend_aarch64_darwin_materialize import (
    copy_large_aggregate_value_to_slot,
    materialize_pointer,
    materialize_value,
    materialize_scalar_value_indexed,
    store_large_aggregate_literal_to_address,
)
from .self_backend_aarch64_darwin_regalloc import (
    aarch64_cmpxchg_scalar_projection,
    allocated_register_name,
    allocated_scalar_register_indexed,
    commit_allocated_scalar_result,
    commit_allocated_scalar_result_indexed,
    frame_slot_sp_offset,
)
from .self_backend_aarch64_darwin_slots import (
    copy_address_to_slot,
    copy_address_to_value_slot,
    copy_slot_to_address,
    copy_slot_to_address_parts,
    copy_slot_to_slot_parts,
    copy_slot_to_slot,
    emit_slot_base_address,
    emit_slot_base_address_parts,
    emit_value_slot_base_address,
    load_slot_to_value_regs_parts,
    load_slot_to_value_regs,
    load_value_from_address,
    store_value_regs_to_slot,
    store_value_regs_to_slot_parts,
    store_value_regs_to_value_slot,
    store_value_to_address,
    zero_address,
    zero_slot,
    zero_slot_parts,
)
from .self_backend_aarch64_darwin_symbols import asm_symbol, sanitize_label
from .self_backend_ir import (
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_ATOMICRMW,
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_CALL,
    PARSED_INSTRUCTION_KIND_CMPXCHG,
    PARSED_INSTRUCTION_KIND_FENCE,
    PARSED_INSTRUCTION_KIND_GEP,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_STORE,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC,
    ParsedFunction,
    SlotInfo,
    TypeDesc,
    aggregate_member_info,
    parsed_function_has_alloca_slot,
    parsed_function_has_value_slot,
    parsed_function_alloca_slot_offset,
    parsed_function_alloca_slot_type,
    parsed_function_value_slot_offset,
    parsed_function_value_slot_type,
    _PARSED_INSTRUCTION_KIND_IDS,
)
from .self_backend_module_symbols import PreparedModuleSymbols
from .self_backend_target_match import aarch64_has_rcpc
from .self_backend_parse import (
    const_int_from_value,
    decode_global_name,
    is_aggregate_literal_value,
)
from .self_backend_value_arena import CompilerInt2, CompilerInt4
from .self_backend_kernel import (
    _scalar_window_is_complete,
    TYPE_KIND_FP,
    TYPE_KIND_INT,
    TYPE_KIND_PTR,
    IndexedFunctionKernel,
)


def _atomic_width_check(
    func: ParsedFunction,
    kind: str,
    value_type: TypeDesc,
    allowed: tuple = ("i8", "i16", "i32", "i64"),
    *,
    allow_pointer: bool = False,
) -> None:
    if allow_pointer and value_type.is_ptr:
        return
    if value_type.describe() not in allowed:
        raise BackendUnavailable(
            f"self backend {kind} supports only {'/'.join(allowed)} operands in "
            f"{func.name!r}: {value_type.describe()}"
        )


def _atomic_size_suffix(value_type: TypeDesc) -> str:
    if value_type.width == 8:
        return "b"
    if value_type.width == 16:
        return "h"
    return ""


_ATOMIC_RMW_COMPUTE = {
    "add": "add",
    "sub": "sub",
    "and": "and",
    "or": "orr",
    "xor": "eor",
}

_ACQUIRE_OR_STRONGER = ("acquire", "acq_rel", "seq_cst")
_RELEASE_OR_STRONGER = ("release", "acq_rel", "seq_cst")


def _exclusive_pair_ops(func, kind: str, ordering: str, suffix: str) -> tuple[str, str]:
    """Load/store-exclusive mnemonics for one LL/SC loop of ``ordering``.

    The C/C++11 -> ARMv8 mapping LLVM's AtomicExpand uses without LSE: an
    acquire-or-stronger ordering takes LDAXR, a release-or-stronger one takes
    STLXR, and monotonic needs only exclusivity. LDAXR/STLXR is RCsc, so the
    acq_rel pair also implements seq_cst.
    """
    if ordering not in ("monotonic",) + _ACQUIRE_OR_STRONGER + ("release",):
        raise BackendUnavailable(
            f"self backend {kind} ordering {ordering!r} is not supported in {func.name!r}"
        )
    load_op = "ldaxr" if ordering in _ACQUIRE_OR_STRONGER else "ldxr"
    store_op = "stlxr" if ordering in _RELEASE_OR_STRONGER else "stxr"
    return load_op + suffix, store_op + suffix


_LSE_RMW_BASE = {
    "add": "ldadd",
    "sub": "ldadd",
    "and": "ldclr",
    "or": "ldset",
    "xor": "ldeor",
    "xchg": "swp",
}

_LSE_ORDERING_SUFFIX = {
    "monotonic": "",
    "acquire": "a",
    "release": "l",
    "acq_rel": "al",
    "seq_cst": "al",
}


def _lse_atomics_available(module_symbols: PreparedModuleSymbols) -> bool:
    """Every arm64 macOS machine implements ARMv8.1 LSE (Apple M1 and later).

    Linux AArch64 does not guarantee it (Cortex-A53/A72 are ARMv8.0), so that
    target keeps the exclusive-monitor loops.
    """
    from .self_backend_target_match import is_aarch64_darwin_triple

    return is_aarch64_darwin_triple(module_symbols.target_triple)


def _cmpxchg_merged_ordering(success: str, failure: str) -> str:
    # LLVM's AtomicCmpXchgInst::getMergedOrdering: one LL/SC loop carries
    # both orderings, so its load-exclusive must also meet the failure order.
    if failure == "seq_cst":
        return "seq_cst"
    if failure == "acquire":
        if success == "monotonic":
            return "acquire"
        if success == "release":
            return "acq_rel"
    return success


def _x_register(number: int) -> str:
    # A typed int parameter: a standalone --python-library compile treats
    # this package's imports as CPython, and str() of such a call result
    # inside the large emitters cannot publish into its output slot.
    return "x" + str(number)


def _w_register(number: int) -> str:
    return "w" + str(number)


def _indexed_scalar_mem_load_op(type_header: CompilerInt4) -> str:
    if type_header.first == TYPE_KIND_INT and type_header.second <= 8:
        return "ldrb"
    if type_header.first == TYPE_KIND_INT and type_header.second <= 16:
        return "ldrh"
    return "ldr"


def _indexed_scalar_mem_store_op(type_header: CompilerInt4) -> str:
    if type_header.first == TYPE_KIND_INT and type_header.second <= 8:
        return "strb"
    if type_header.first == TYPE_KIND_INT and type_header.second <= 16:
        return "strh"
    return "str"


def _scalar_access_bytes(header: CompilerInt4) -> int:
    if header.first == TYPE_KIND_PTR:
        return 8
    if header.first == TYPE_KIND_FP and header.second in (32, 64):
        return header.second // 8
    if header.first == TYPE_KIND_INT and header.second in (1, 8, 16, 32, 64):
        return max(1, header.second // 8)
    return 0


def adjacent_gep_memory_address(
    kernel: IndexedFunctionKernel, block_id: int, position: int,
) -> CompilerInt4:
    """Return (GEP value, base ref, pointer type, byte offset), or first=-1."""
    missing = CompilerInt4(-1, -1, -1, 0)
    block: CompilerInt4 = kernel.block_fact(block_id)
    if position < 0 or position + 1 >= block.second:
        return missing
    producer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position)
    consumer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position + 1)
    if producer.first != PARSED_INSTRUCTION_KIND_GEP or consumer.third:
        return missing
    if consumer.first not in (PARSED_INSTRUCTION_KIND_LOAD, PARSED_INSTRUCTION_KIND_STORE):
        return missing
    definition: CompilerInt4 = kernel.instruction_fact_by_id(block.first + position)
    if definition.first < 0 or kernel.last_use(block_id, definition.first) != position + 1:
        return missing
    memory: CompilerInt4 = kernel.instruction_record(consumer.second)
    pointer = memory.third if consumer.first == PARSED_INSTRUCTION_KIND_LOAD else memory.fourth
    if pointer != definition.first:
        return missing
    if consumer.first == PARSED_INSTRUCTION_KIND_STORE and memory.second == pointer:
        return missing
    access_bytes = _scalar_access_bytes(kernel.type_header(memory.first))
    if access_bytes == 0:
        return missing
    header: CompilerInt4 = kernel.gep_header(producer.second)
    span: CompilerInt4 = kernel.gep_span(producer.second)
    element: CompilerInt4 = kernel.type_header(header.first)
    if element.first != TYPE_KIND_INT or element.second != 8 or span.first != 1:
        return missing
    index: CompilerInt2 = kernel.gep_index(header.fourth)
    index_type: CompilerInt4 = kernel.type_header(index.first)
    if index.second >= 0 or index_type.first != TYPE_KIND_INT or not 0 < index_type.second <= 64:
        return missing
    token = kernel.call_texts[-index.second - 1]
    # Only small immediates can win. Avoid host/native integer-projection
    # differences while parsing arbitrarily wide constant spellings.
    if len(token) > 6:
        return missing
    offset = const_int_from_value(token)
    if offset is None:
        return missing
    # The bounded spelling already fits every signed type of width >=32.
    # Keep shifts below 32 so native raw integers cannot wrap a 1<<63 mask.
    if index_type.second < 32:
        modulus = 1 << index_type.second
        offset = offset & (modulus - 1)
        if offset >= modulus // 2:
            offset -= modulus
    scaled = offset >= 0 and offset % access_bytes == 0 and offset // access_bytes <= 4095
    if not scaled and not -256 <= offset <= 255:
        return missing
    return CompilerInt4(definition.first, header.third, header.second, offset)


def _page_access_symbol(
    kernel: IndexedFunctionKernel,
    pointer_ref: int,
    access_bytes: int,
    module_symbols: PreparedModuleSymbols,
) -> str:
    """Assembler symbol of a global a scalar access may address with
    ``adrp`` + PAGEOFF, or "".

    The scaled offset field needs the global on at least ``access_bytes``;
    a packed record or byte array may sit on fewer.

    The global must resolve in this linkage unit (defined here or an
    ``external dso_local`` declaration) and not be thread-local; anything
    else keeps its GOT or TLV address sequence.
    """
    if pointer_ref >= 0:
        return ""
    text = kernel.call_texts[-pointer_ref - 1]
    if text.startswith("gep0:"):
        name = text[5:]
    elif text.startswith("@"):
        name = decode_global_name(text)
    else:
        return ""
    if name in module_symbols.thread_local_symbols:
        return ""
    if name not in module_symbols.defined_symbols and name not in module_symbols.local_external_symbols:
        return ""
    low_alignments = module_symbols.low_alignments
    if low_alignments is not None and low_alignments.get(name, 8) < access_bytes:
        return ""
    return asm_symbol(name, module_symbols)


def _register_index_name(kernel: IndexedFunctionKernel, index_ref: int) -> str:
    # adjacent_gep_register_address admitted only an i64 index with a
    # register, so its name is the X register.
    type_id = kernel.value_type_id(index_ref)
    register = allocated_scalar_register_indexed(kernel, index_ref, type_id)
    if register < 0:
        raise BackendUnavailable("register-offset index lost its register")
    return reg_name_indexed(kernel, type_id, register)


def adjacent_index_shift(
    kernel: IndexedFunctionKernel, block_id: int, gep_position: int,
) -> CompilerInt4:
    """Return (shift value, source ref, amount, 0), or first=-1.

    The instruction right before the GEP at ``gep_position`` is
    ``shl i64 %src, k`` (0 < k < 64) whose only use is that GEP's single
    i64 index, so the address can take ``%src`` shifted by ``k``.
    """
    missing = CompilerInt4(-1, -1, 0, 0)
    if gep_position < 1:
        return missing
    block: CompilerInt4 = kernel.block_fact(block_id)
    if gep_position >= block.second:
        return missing
    producer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + gep_position - 1)
    consumer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + gep_position)
    if producer.first != PARSED_INSTRUCTION_KIND_BINOP or consumer.first != PARSED_INSTRUCTION_KIND_GEP:
        return missing
    shift: CompilerInt4 = kernel.instruction_record(producer.second)
    if kernel.call_texts[shift.first] != "shl" or shift.third < 0 or shift.fourth >= 0:
        return missing
    shift_type: CompilerInt4 = kernel.type_header(shift.second)
    if shift_type.first != TYPE_KIND_INT or shift_type.second != 64:
        return missing
    amount_text = kernel.call_texts[-shift.fourth - 1]
    if len(amount_text) > 2:
        return missing
    amount = const_int_from_value(amount_text)
    if amount is None or amount <= 0 or amount >= 64:
        return missing
    definition: CompilerInt4 = kernel.instruction_fact_by_id(block.first + gep_position - 1)
    if definition.first < 0 or kernel.last_use(block_id, definition.first) != gep_position:
        return missing
    span: CompilerInt4 = kernel.gep_span(consumer.second)
    if span.first != 1:
        return missing
    header: CompilerInt4 = kernel.gep_header(consumer.second)
    index: CompilerInt2 = kernel.gep_index(header.fourth)
    if index.second != definition.first:
        return missing
    return CompilerInt4(definition.first, shift.third, amount, 0)


def adjacent_gep_register_address(
    kernel: IndexedFunctionKernel, block_id: int, position: int,
) -> CompilerInt4:
    """Return (base ref, pointer type, index ref, shift), or third=-1.

    ``gep T, ptr %p, i64 %i`` whose only use is the directly following
    non-volatile integer/pointer load or store address is selected as
    ``[Xp, Xi]`` (T one byte) or ``[Xp, Xi, lsl #log2(size)]`` (T's size equal
    to the access size), when %i has a register and %p has one or is a
    global (materialized into x9; the base ref is then negative). A byte
    GEP whose index is ``shl i64 %j, k`` used only there, with 2^k the
    access size, takes ``[Xp, Xj, lsl #k]`` (``adjacent_index_shift``; the
    shift then emits nothing). The GEP emits nothing. The GEP, its access
    and the shift query this, so the decision depends only on the kernel
    and the finished register assignment.
    """
    missing = CompilerInt4(-1, -1, -1, 0)
    block: CompilerInt4 = kernel.block_fact(block_id)
    if position < 0 or position + 1 >= block.second:
        return missing
    producer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position)
    consumer: CompilerInt4 = kernel.instruction_metadata_by_id(block.first + position + 1)
    if producer.first != PARSED_INSTRUCTION_KIND_GEP or consumer.third:
        return missing
    if consumer.first not in (PARSED_INSTRUCTION_KIND_LOAD, PARSED_INSTRUCTION_KIND_STORE):
        return missing
    definition: CompilerInt4 = kernel.instruction_fact_by_id(block.first + position)
    if definition.first < 0 or kernel.last_use(block_id, definition.first) != position + 1:
        return missing
    memory: CompilerInt4 = kernel.instruction_record(consumer.second)
    pointer = memory.third if consumer.first == PARSED_INSTRUCTION_KIND_LOAD else memory.fourth
    if pointer != definition.first:
        return missing
    if consumer.first == PARSED_INSTRUCTION_KIND_STORE and memory.second == pointer:
        return missing
    access: CompilerInt4 = kernel.type_header(memory.first)
    if access.first not in (TYPE_KIND_INT, TYPE_KIND_PTR):
        return missing
    access_bytes = _scalar_access_bytes(access)
    if access_bytes == 0:
        return missing
    header: CompilerInt4 = kernel.gep_header(producer.second)
    span: CompilerInt4 = kernel.gep_span(producer.second)
    if span.first != 1:
        return missing
    if header.third < 0:
        base_text = kernel.call_texts[-header.third - 1]
        if not (base_text.startswith("@") or base_text.startswith("gep0:")):
            return missing
    element: CompilerInt4 = kernel.type_header(header.first)
    if element.first not in (TYPE_KIND_INT, TYPE_KIND_PTR):
        return missing
    element_bytes = _scalar_access_bytes(element)
    index: CompilerInt2 = kernel.gep_index(header.fourth)
    index_type: CompilerInt4 = kernel.type_header(index.first)
    if index.second < 0 or index_type.first != TYPE_KIND_INT or index_type.second != 64:
        return missing
    index_ref = index.second
    shift = -1
    if element_bytes == 1 and element.first == TYPE_KIND_INT and element.second == 8:
        shift = 0
        scaled: CompilerInt4 = adjacent_index_shift(kernel, block_id, position)
        if scaled.first >= 0 and (1 << scaled.third) == access_bytes and scaled.third <= 3:
            index_ref = scaled.second
            shift = scaled.third
    elif element_bytes == access_bytes:
        if element_bytes == 2:
            shift = 1
        elif element_bytes == 4:
            shift = 2
        elif element_bytes == 8:
            shift = 3
    if shift < 0:
        return missing
    if header.third >= 0 and allocated_scalar_register_indexed(kernel, header.third, header.second) < 0:
        return missing
    if allocated_scalar_register_indexed(kernel, index_ref, index.first) < 0:
        return missing
    return CompilerInt4(header.third, header.second, index_ref, shift)


def _indexed_scalar_stack_load_op(type_header: CompilerInt4) -> str:
    if type_header.first == TYPE_KIND_INT and type_header.second <= 8:
        return "ldurb"
    if type_header.first == TYPE_KIND_INT and type_header.second <= 16:
        return "ldurh"
    return "ldur"


def _indexed_scalar_stack_store_op(type_header: CompilerInt4) -> str:
    if type_header.first == TYPE_KIND_INT and type_header.second <= 8:
        return "sturb"
    if type_header.first == TYPE_KIND_INT and type_header.second <= 16:
        return "sturh"
    return "stur"


def _indexed_scalar_type(type_header: CompilerInt4) -> bool:
    return type_header.first in (TYPE_KIND_INT, TYPE_KIND_FP, TYPE_KIND_PTR)


def _indexed_zero_store_register(type_header: CompilerInt4, value_ref: int, value: str) -> str:
    """The zero register that stores constant ``value``, or "" when it is not zero."""
    if value_ref >= 0 or type_header.first not in (TYPE_KIND_INT, TYPE_KIND_PTR):
        return ""
    if _scalar_access_bytes(type_header) == 0:
        return ""
    if value not in ("0", "null", "false", "zeroinitializer"):
        return ""
    if type_header.first == TYPE_KIND_PTR or type_header.second > 32:
        return "xzr"
    return "wzr"


def _indexed_scalar_slot_access(
    kernel: IndexedFunctionKernel,
    type_id: int,
    offset: int,
    reg_index: int,
    *,
    store: bool,
    func: ParsedFunction | None = None,
    reg_override: str = "",
) -> list[str]:
    type_header: CompilerInt4 = kernel.type_header(type_id)
    reg = reg_override if reg_override else reg_name_indexed(kernel, type_id, reg_index)
    op = (
        _indexed_scalar_stack_store_op(type_header)
        if store
        else _indexed_scalar_stack_load_op(type_header)
    )
    if offset > 255:
        position = frame_slot_sp_offset(func, offset, _scalar_access_bytes(type_header))
        if position >= 0:
            scaled_op = (
                _indexed_scalar_mem_store_op(type_header)
                if store
                else _indexed_scalar_mem_load_op(type_header)
            )
            return [emitted_memory_instruction_line(scaled_op, reg, "sp", position)]
        lines = emit_slot_base_address_parts(offset, "x15")
        lines.append(emitted_memory_instruction_line(op, reg, "x15"))
        return lines
    return [emitted_memory_instruction_line(op, reg, "x29", -offset)]


def emit_memory_instruction_by_id(
    func: ParsedFunction,
    kind_id: int,
    data: int | tuple,
    module_symbols: PreparedModuleSymbols,
    *,
    indexed_kernel: IndexedFunctionKernel | None = None,
    block_id: int = -1,
    instruction_index: int = -1,
    indexed_dest_id: int = -1,
    pointer_override_ref: int = -1,
    pointer_override_type: int = -1,
    memory_offset: int = 0,
    memory_index_ref: int = -1,
    memory_index_shift: int = 0,
) -> list[str] | None:
    if kind_id == _PARSED_INSTRUCTION_KIND_IDS["syscall6"]:
        from .self_backend_target_match import is_aarch64_linux_triple
        if not is_aarch64_linux_triple(module_symbols.target_triple):
            raise BackendUnavailable("raw AArch64 syscall6 requires Linux")
        dest, values = data
        lines = []
        for value, index in zip(values, (8, 0, 1, 2, 3, 4, 5)):
            lines.extend(materialize_value(func, value, TypeDesc("int", 64), index, module_symbols))
        lines.append(emitted_fixed_instruction_line("svc #0"))
        if parsed_function_has_value_slot(func, dest):
            lines.extend(store_value_regs_to_value_slot(func, dest, 0))
        return lines
    indexed_dest_has_slot = bool(
        indexed_kernel is not None
        and indexed_dest_id >= 0
        and indexed_kernel.value_slot_id(indexed_dest_id) >= 0
    )
    # Preserve the slot lookup above, including malformed-input failures.
    # Calls are owned by compute lowering; do not walk memory-only cases.
    if kind_id == PARSED_INSTRUCTION_KIND_CALL:
        return None

    if kind_id == PARSED_INSTRUCTION_KIND_ALLOCA:
        return []

    if kind_id == PARSED_INSTRUCTION_KIND_STORE:
        if indexed_kernel is not None:
            store_record: CompilerInt4 = indexed_kernel.instruction_record(data)
            value_type_id = store_record.first
            value_type_header: CompilerInt4 = indexed_kernel.type_header(
                value_type_id
            )
            value = (
                indexed_kernel.value_name(store_record.second)
                if store_record.second >= 0
                else indexed_kernel.call_texts[-store_record.second - 1]
            )
            pointer_ref = store_record.fourth
            pointer_type = store_record.third
            if pointer_override_type >= 0:
                pointer_ref = pointer_override_ref
                pointer_type = pointer_override_type
            ptr_name = (
                indexed_kernel.value_name(pointer_ref)
                if pointer_ref >= 0
                else indexed_kernel.call_texts[-pointer_ref - 1]
            )
            if _indexed_scalar_type(value_type_header):
                alloca_type_id = (
                    indexed_kernel.alloca_type_id(store_record.fourth)
                    if store_record.fourth >= 0 and pointer_override_type < 0
                    else -1
                )
                storage_matches = alloca_type_id == value_type_id
                if alloca_type_id >= 0 and not storage_matches:
                    alloca_type_header_is_scalar = False
                    if type(indexed_kernel) is IndexedFunctionKernel:
                        alloca_type_header_scalar_id = alloca_type_id
                        alloca_type_header_is_scalar = _scalar_window_is_complete(
                            indexed_kernel.type_scalars, alloca_type_header_scalar_id, 12, 0
                        )
                        if alloca_type_header_is_scalar:
                            alloca_type_header_scalar = indexed_kernel.type_scalars.get_unchecked(
                                alloca_type_header_scalar_id * 12 + 0
                            )
                        else:
                            alloca_type_header: CompilerInt4 = indexed_kernel.type_header(alloca_type_header_scalar_id)
                    else:
                        alloca_type_header: CompilerInt4 = indexed_kernel.type_header(alloca_type_id)
                    storage_matches = (
                        (alloca_type_header_scalar if alloca_type_header_is_scalar else alloca_type_header.first) == TYPE_KIND_PTR
                        and value_type_header.first == TYPE_KIND_PTR
                    )
                if storage_matches:
                    # Store a zero constant from the zero register and an
                    # allocated value from its own register: neither needs a
                    # scratch copy before the slot store.
                    source_register = _indexed_zero_store_register(
                        value_type_header, store_record.second, value,
                    )
                    if not source_register and store_record.second >= 0:
                        allocated_source = allocated_scalar_register_indexed(
                            indexed_kernel, store_record.second, value_type_id,
                        )
                        if allocated_source >= 0:
                            source_register = reg_name_indexed(
                                indexed_kernel, value_type_id, allocated_source,
                            )
                    lines = []
                    if not source_register:
                        lines = materialize_scalar_value_indexed(
                            func,
                            indexed_kernel,
                            value,
                            value_type_id,
                            9,
                            module_symbols,
                            value_id=store_record.second,
                        )
                    lines.extend(
                        _indexed_scalar_slot_access(
                            indexed_kernel,
                            value_type_id,
                            indexed_kernel.alloca_offset(store_record.fourth),
                            9,
                            store=True,
                            func=func,
                            reg_override=source_register,
                        )
                    )
                    return lines
                value_register = allocated_scalar_register_indexed(
                    indexed_kernel, store_record.second, value_type_id,
                )
                zero_value = store_record.second < 0 and _scalar_access_bytes(value_type_header) > 0 and value_type_header.first in (TYPE_KIND_INT, TYPE_KIND_PTR) and value in (
                    "0", "null", "false", "zeroinitializer",
                )
                base_register = -1
                if store_record.second >= 0 or zero_value or memory_index_ref >= 0:
                    base_register = allocated_scalar_register_indexed(
                        indexed_kernel, pointer_ref, pointer_type,
                    )
                lines = []
                base_name = "x9"
                page_symbol = ""
                if (memory_index_ref < 0 and memory_offset == 0
                        and value_type_header.first in (TYPE_KIND_INT, TYPE_KIND_PTR)):
                    page_symbol = _page_access_symbol(
                        indexed_kernel, pointer_ref, _scalar_access_bytes(value_type_header), module_symbols,
                    )
                if page_symbol:
                    lines.append(emitted_page_line("x9", page_symbol))
                elif base_register >= 0:
                    base_name = reg_name_indexed(indexed_kernel, pointer_type, base_register)
                else:
                    lines.extend(materialize_scalar_value_indexed(
                        func, indexed_kernel, ptr_name, pointer_type, 9,
                        module_symbols, value_id=pointer_ref,
                    ))
                value_name = reg_name_indexed(indexed_kernel, value_type_id, 10)
                if zero_value:
                    value_name = "xzr" if value_type_header.first == TYPE_KIND_PTR or value_type_header.second > 32 else "wzr"
                elif value_register >= 0:
                    value_name = reg_name_indexed(indexed_kernel, value_type_id, value_register)
                else:
                    lines.extend(materialize_scalar_value_indexed(
                        func, indexed_kernel, value, value_type_id, 10,
                        module_symbols, value_id=store_record.second,
                    ))
                memory_op = _indexed_scalar_mem_store_op(value_type_header)
                if page_symbol:
                    lines.append(emitted_pageoff_memory_line(memory_op, value_name, "x9", page_symbol))
                    return lines
                if memory_index_ref >= 0:
                    lines.append(emitted_register_offset_memory_line(
                        memory_op, value_name, base_name,
                        _register_index_name(indexed_kernel, memory_index_ref),
                        memory_index_shift,
                    ))
                    return lines
                access_bytes = _scalar_access_bytes(value_type_header)
                if memory_offset < 0 or (access_bytes and memory_offset % access_bytes):
                    memory_op = _indexed_scalar_stack_store_op(value_type_header)
                lines.append(
                    emitted_memory_instruction_line(
                        memory_op,
                        value_name,
                        base_name,
                        memory_offset,
                    )
                )
                return lines
            value_type = indexed_kernel.type_desc(value_type_id)
        else:
            value_type, value, _ptr_type, ptr_name = data
        if value == "zeroinitializer" and (value_type.is_array or value_type.is_struct):
            if (
                parsed_function_has_alloca_slot(func, ptr_name)
                and parsed_function_alloca_slot_type(func, ptr_name).describe()
                == value_type.describe()
            ):
                return zero_slot_parts(
                    parsed_function_alloca_slot_offset(func, ptr_name), value_type, func
                )
            lines = materialize_pointer(func, ptr_name, 9, module_symbols)
            lines.extend(zero_address("x9", value_type.slot_size, func))
            return lines
        if (value_type.is_array or value_type.is_struct) and not aggregate_fits_reg_abi(value_type):
            if is_aggregate_literal_value(value):
                if (
                    parsed_function_has_alloca_slot(func, ptr_name)
                    and parsed_function_alloca_slot_type(func, ptr_name).describe()
                    == value_type.describe()
                ):
                    lines = emit_slot_base_address_parts(
                        parsed_function_alloca_slot_offset(func, ptr_name), "x15"
                    )
                    lines.extend(
                        store_large_aggregate_literal_to_address(
                            value_type,
                            value,
                            "x15",
                            module_symbols=module_symbols,
                        )
                    )
                    return lines
                lines = materialize_pointer(func, ptr_name, 9, module_symbols)
                lines.extend(
                    store_large_aggregate_literal_to_address(
                        value_type,
                        value,
                        "x9",
                        module_symbols=module_symbols,
                    )
                )
                return lines
            if not parsed_function_has_value_slot(func, value):
                raise BackendUnavailable(
                    f"self backend can only store aggregate SSA values from stack slots right now in {func.name!r}: {value}"
                )
            if (
                parsed_function_has_alloca_slot(func, ptr_name)
                and parsed_function_alloca_slot_type(func, ptr_name).describe()
                == value_type.describe()
            ):
                return copy_slot_to_slot_parts(
                    parsed_function_value_slot_offset(func, value),
                    parsed_function_value_slot_type(func, value),
                    parsed_function_alloca_slot_offset(func, ptr_name),
                    value_type,
                    func,
                )
            lines = materialize_pointer(func, ptr_name, 9, module_symbols)
            lines.extend(
                copy_slot_to_address_parts(
                    parsed_function_value_slot_offset(func, value),
                    parsed_function_value_slot_type(func, value),
                    "x9",
                    func,
                )
            )
            return lines
        if (
            parsed_function_has_alloca_slot(func, ptr_name)
            and parsed_function_alloca_slot_type(func, ptr_name).describe()
            == value_type.describe()
        ):
            lines = materialize_value(func, value, value_type, 9, module_symbols)
            lines.extend(
                store_value_regs_to_slot_parts(
                    parsed_function_alloca_slot_offset(func, ptr_name),
                    value_type,
                    9,
                )
            )
            return lines
        lines = materialize_pointer(func, ptr_name, 9, module_symbols)
        lines.extend(materialize_value(func, value, value_type, 10, module_symbols))
        lines.extend(store_value_to_address("x9", value_type, 10))
        return lines

    if kind_id == PARSED_INSTRUCTION_KIND_LOAD_ATOMIC:
        if indexed_kernel is not None and isinstance(data, int):
            record: CompilerInt4 = indexed_kernel.instruction_record(data)
            atomic: CompilerInt4 = indexed_kernel.instruction_record(data + 1)
            value_type = indexed_kernel.type_desc(record.first)
            ordering = indexed_kernel.call_texts[atomic.first]
            dest = indexed_kernel.value_name(indexed_dest_id)
            ptr_name = indexed_kernel.value_name(record.third) if record.third >= 0 else indexed_kernel.call_texts[-record.third - 1]
        else:
            dest, value_type, _ptr_type, ptr_name, ordering = data[:5]
        if not (indexed_dest_has_slot if indexed_kernel is not None else parsed_function_has_value_slot(func, dest)):
            return []
        _atomic_width_check(func, "load_atomic", value_type, allow_pointer=True)
        # A load may read its address register and define that same register
        # in one instruction. No address copy is needed for an allocated base.
        address_register = None
        if indexed_kernel is not None and isinstance(data, int):
            base_register = allocated_scalar_register_indexed(
                indexed_kernel, record.third, record.second,
            )
            if base_register >= 0:
                address_register = _x_register(base_register)
        else:
            address_register = allocated_register_name(func, ptr_name, _ptr_type)
        lines = []
        page_symbol = ""
        if (address_register is None and indexed_kernel is not None and isinstance(data, int)
                and ordering not in ("acquire", "seq_cst")
                and (value_type.is_int or value_type.is_ptr)):
            page_symbol = _page_access_symbol(
                indexed_kernel, record.third, 8 if value_type.is_ptr else value_type.width // 8, module_symbols,
            )
        if page_symbol:
            address_register = "x9"
            lines.append(emitted_page_line("x9", page_symbol))
        elif address_register is None:
            address_register = "x9"
            if indexed_kernel is not None and isinstance(data, int):
                lines = materialize_scalar_value_indexed(
                    func, indexed_kernel, ptr_name, record.second, 9, module_symbols,
                    value_id=record.third,
                )
            else:
                lines = materialize_pointer(func, ptr_name, 9, module_symbols)
        result_register_name = None
        if indexed_kernel is not None and isinstance(data, int) and value_type.is_int:
            result_register = allocated_scalar_register_indexed(
                indexed_kernel, indexed_dest_id, record.first,
            )
            if result_register >= 0:
                result_register_name = reg_name(value_type, result_register)
        elif value_type.is_int:
            result_register_name = allocated_register_name(func, dest, value_type)
        # LLVM's AArch64 selection: seq_cst loads are LDAR (ordered after an
        # earlier STLR), acquire loads the RCpc LDAPR where FEAT_LRCPC is
        # guaranteed, which need not wait for earlier release stores.
        load_op = mem_load_op(value_type)
        if ordering == "seq_cst" or (
                ordering == "acquire"
                and not aarch64_has_rcpc(module_symbols.target_triple)):
            load_op = "ldar" + _atomic_size_suffix(value_type)
        elif ordering == "acquire":
            load_op = "ldapr" + _atomic_size_suffix(value_type)
        if page_symbol:
            lines.append(emitted_pageoff_memory_line(
                load_op,
                result_register_name if result_register_name is not None else reg_name(value_type, 10),
                "x9", page_symbol,
            ))
        else:
            lines.append(
                emitted_memory_instruction_line(
                    load_op,
                    result_register_name if result_register_name is not None else reg_name(value_type, 10),
                    address_register,
                )
            )
        if result_register_name is None:
            lines.extend(store_value_regs_to_value_slot(func, dest, 10))
        return lines

    if kind_id == PARSED_INSTRUCTION_KIND_STORE_ATOMIC:
        if indexed_kernel is not None and isinstance(data, int):
            record: CompilerInt4 = indexed_kernel.instruction_record(data)
            atomic: CompilerInt4 = indexed_kernel.instruction_record(data + 1)
            value_type = indexed_kernel.type_desc(record.first)
            ordering = indexed_kernel.call_texts[atomic.first]
            ptr_name = indexed_kernel.value_name(record.fourth) if record.fourth >= 0 else indexed_kernel.call_texts[-record.fourth - 1]
            value = indexed_kernel.value_name(record.second) if record.second >= 0 else indexed_kernel.call_texts[-record.second - 1]
        else:
            value_type, value, _ptr_type, ptr_name, ordering = data[:5]
        _atomic_width_check(func, "store_atomic", value_type, allow_pointer=True)
        address_register = "x9"
        value_register = reg_name(value_type, 10)
        if indexed_kernel is not None and isinstance(data, int):
            # Operands already in allocated registers are used in place, and
            # a zero value is the zero register (LLVM: ``stlr wzr, [x1]``).
            lines = []
            base_register = -1
            if record.fourth >= 0:
                base_register = allocated_scalar_register_indexed(
                    indexed_kernel, record.fourth, record.third,
                )
            if base_register >= 0:
                address_register = _x_register(base_register)
            else:
                lines = materialize_scalar_value_indexed(
                    func, indexed_kernel, ptr_name, record.third, 9, module_symbols,
                    value_id=record.fourth,
                )
            source_register = -1
            if record.second >= 0:
                source_register = allocated_scalar_register_indexed(
                    indexed_kernel, record.second, record.first,
                )
            if source_register >= 0:
                value_register = reg_name(value_type, source_register)
            elif record.second < 0 and const_int_from_value(value) == 0:
                value_register = "xzr" if value_type.is_ptr or value_type.width == 64 else "wzr"
            else:
                lines.extend(materialize_scalar_value_indexed(
                    func, indexed_kernel, value, record.first, 10, module_symbols,
                    value_id=record.second,
                ))
        else:
            # The same choices for a legacy (tuple) payload, by value name, so
            # both payload forms emit the same instructions.
            lines = []
            base_name = allocated_register_name(func, ptr_name, _ptr_type)
            if base_name is not None:
                address_register = base_name
            else:
                lines = materialize_pointer(func, ptr_name, 9, module_symbols)
            value_name = allocated_register_name(func, value, value_type)
            if value_name is not None:
                value_register = value_name
            elif not value.startswith("%") and const_int_from_value(value) == 0:
                value_register = "xzr" if value_type.is_ptr or value_type.width == 64 else "wzr"
            else:
                lines.extend(materialize_value(func, value, value_type, 10, module_symbols))
        store_op = (
            "stlr" + _atomic_size_suffix(value_type)
            if ordering in ("release", "seq_cst") else mem_store_op(value_type)
        )
        lines.append(
            emitted_memory_instruction_line(
                store_op,
                value_register,
                address_register,
            )
        )
        return lines

    if kind_id == PARSED_INSTRUCTION_KIND_ATOMICRMW:
        dest, op, _ptr_type, ptr_name, value_type, value, ordering = data
        _atomic_width_check(func, "atomicrmw", value_type, allow_pointer=op == "xchg")
        load_exclusive, store_exclusive = _exclusive_pair_ops(
            func, "atomicrmw", ordering, _atomic_size_suffix(value_type)
        )
        address_register = allocated_register_name(func, ptr_name, _ptr_type)
        lines = []
        if address_register is None:
            address_register = "x9"
            lines = materialize_pointer(func, ptr_name, 9, module_symbols)
        r_val = reg_name(value_type, 10)
        r_old = reg_name(value_type, 11)
        r_new = reg_name(value_type, 12)
        if _lse_atomics_available(module_symbols):
            # One LSE instruction (LLVM's +lse lowering): sub adds the
            # negation and and clears the complement.  Rs is only read, so an
            # allocated operand is used in place; the old value lands in r_old.
            source = allocated_register_name(func, value, value_type)
            if op in ("sub", "and"):
                if source is None:
                    lines.extend(materialize_value(func, value, value_type, 10, module_symbols))
                    source = r_val
                lines.append(emitted_scalar_register_line("neg" if op == "sub" else "mvn", r_val, source))
                source = r_val
            elif source is None:
                lines.extend(materialize_value(func, value, value_type, 10, module_symbols))
                source = r_val
            mnemonic = (
                _LSE_RMW_BASE[op] + _LSE_ORDERING_SUFFIX[ordering]
                + _atomic_size_suffix(value_type)
            )
            lines.append(emitted_atomic_instruction_line(mnemonic, source, address_register, r_old))
        else:
            lines.extend(materialize_value(func, value, value_type, 10, module_symbols))
            label = "Lat_" + sanitize_label(func.name) + "_" + sanitize_label(dest)
            lines.append(f"{label}:")
            lines.append(emitted_atomic_instruction_line(load_exclusive, r_old, address_register))
            if op == "xchg":
                lines.append(emitted_move_register_line(r_new, r_val))
            else:
                lines.append(emitted_scalar_register_line(_ATOMIC_RMW_COMPUTE[op], r_new, r_old, r_val))
            lines.append(emitted_atomic_instruction_line(store_exclusive, "w13", address_register, r_new))
            lines.append(emitted_branch_line("cbnz", label, "w13"))
        used = (indexed_kernel.value_is_used(indexed_dest_id) if indexed_kernel is not None
                else value_has_uses(func, dest))
        if (not value_type.is_int or used) and (
            indexed_dest_has_slot if indexed_kernel is not None else parsed_function_has_value_slot(func, dest)
        ):
            allocated = allocated_register_name(func, dest, value_type) if value_type.is_int else None
            if allocated is None:
                lines.extend(store_value_regs_to_value_slot(func, dest, 11))
            else:
                lines.append(emitted_move_register_line(allocated, r_old))
        return lines

    if kind_id == PARSED_INSTRUCTION_KIND_CMPXCHG:
        (
            dest,
            pair_type,
            _ptr_type,
            ptr_name,
            value_type,
            expected,
            desired,
            success,
            failure,
        ) = data
        _atomic_width_check(func, "cmpxchg", value_type)
        load_exclusive, store_exclusive = _exclusive_pair_ops(
            func, "cmpxchg", _cmpxchg_merged_ordering(success, failure),
            _atomic_size_suffix(value_type),
        )
        projection: CompilerInt4 = aarch64_cmpxchg_scalar_projection(func, block_id, instruction_index)
        projected_register = -1
        if projection.first >= 0 and indexed_kernel is not None:
            projected_register = allocated_scalar_register_indexed(
                indexed_kernel, projection.first, projection.second,
            )
        r_exp = reg_name(value_type, 10)
        r_des = reg_name(value_type, 11)
        old_register = projected_register if projection.first >= 0 and projection.third == 0 and projected_register >= 0 else 12
        r_old = reg_name(value_type, old_register)
        address_register = allocated_register_name(func, ptr_name, _ptr_type)
        lines = []
        # Register donation may put the observed result in the address's old
        # home. Preserve that address for the store/retry before overwriting it.
        if address_register is None or address_register == _x_register(old_register):
            address_register = "x9"
            lines = materialize_pointer(func, ptr_name, 9, module_symbols)
        if _lse_atomics_available(module_symbols) and value_type.width in (32, 64):
            # LLVM's +lse lowering without the scratch copies: CAS reads Rt
            # and only writes Rs, so a desired value already in a register
            # other than the observed result's (or zero, as ZR) is Rt itself;
            # a small constant expectation seeds Rs directly and is compared
            # as an immediate, an allocated one is copied once and compared
            # where it is.
            old_number = str(old_register)
            desired_register = allocated_register_name(func, desired, value_type)
            if desired_register is None and const_int_from_value(desired) == 0:
                desired_register = "xzr" if value_type.width == 64 else "wzr"
            if desired_register is None or desired_register[1:] == old_number:
                lines.extend(materialize_value(func, desired, value_type, 11, module_symbols))
                desired_register = r_des
            expected_constant = const_int_from_value(expected)
            expected_register = allocated_register_name(func, expected, value_type)
            immediate_compare = expected_constant is not None and 0 <= expected_constant <= 4095
            if immediate_compare:
                lines.extend(materialize_value(func, expected, value_type, old_register, module_symbols))
            else:
                if expected_register is None or expected_register[1:] == old_number:
                    lines.extend(materialize_value(func, expected, value_type, 10, module_symbols))
                    expected_register = r_exp
                lines.append(emitted_move_register_line(r_old, expected_register))
            ordering_suffix = _LSE_ORDERING_SUFFIX[_cmpxchg_merged_ordering(success, failure)]
            lines.append(
                emitted_atomic_instruction_line(
                    "cas" + ordering_suffix + _atomic_size_suffix(value_type),
                    r_old, address_register, desired_register,
                )
            )
            # Emit the compare only now: direct instruction capture records
            # each line when its helper runs, so helpers run in output order.
            if immediate_compare:
                lines.append(emitted_compare_immediate_line(r_old, expected_constant))
            else:
                lines.append(emitted_compare_register_line(r_old, expected_register))
        elif _lse_atomics_available(module_symbols):
            lines.extend(materialize_value(func, expected, value_type, 10, module_symbols))
            lines.extend(materialize_value(func, desired, value_type, 11, module_symbols))
            # CAS returns the observed value in its Rs operand; seed that
            # register with the expected value, keep the expected copy for
            # the success flag, and compare after (LLVM's +lse lowering).
            # Both operands stay in scratch registers so neither can share a
            # register with the observed result.
            ordering_suffix = _LSE_ORDERING_SUFFIX[_cmpxchg_merged_ordering(success, failure)]
            if value_type.width in (8, 16):
                # CASB/CASH compare the low bits and zero-extend the observed
                # value; compare against the same zero-extended expectation.
                lines.append(emitted_scalar_immediate_line("and", r_exp, r_exp, 0xff if value_type.width == 8 else 0xffff, radix=16))
            lines.append(emitted_move_register_line(r_old, r_exp))
            lines.append(
                emitted_atomic_instruction_line(
                    "cas" + ordering_suffix + _atomic_size_suffix(value_type),
                    r_old, address_register, r_des,
                )
            )
            lines.append(emitted_compare_register_line(r_old, r_exp))
        else:
            lines.extend(materialize_value(func, expected, value_type, 10, module_symbols))
            lines.extend(materialize_value(func, desired, value_type, 11, module_symbols))
            base = "Lat_" + sanitize_label(func.name) + "_" + sanitize_label(dest)
            lines.append(f"{base}_retry:")
            lines.append(emitted_atomic_instruction_line(load_exclusive, r_old, address_register))
            lines.append(emitted_compare_register_line(r_old, r_exp))
            lines.append(emitted_branch_line("b.ne", base + "_fail"))
            lines.append(emitted_atomic_instruction_line(store_exclusive, "w13", address_register, r_des))
            lines.append(emitted_branch_line("cbnz", base + "_retry", "w13"))
            lines.append(emitted_branch_line("b", base + "_done"))
            lines.append(f"{base}_fail:")
            lines.append(emitted_fixed_instruction_line("clrex"))
            lines.append(f"{base}_done:")
        if projection.first >= 0 and indexed_kernel is not None:
            projected_name = indexed_kernel.value_name(projection.first)
            if projection.third == 0:
                if projected_register < 0:
                    lines.extend(store_value_regs_to_value_slot(func, projected_name, old_register))
            else:
                flag_register = projected_register if projected_register >= 0 else 14
                lines.append(emitted_cset_line(_w_register(flag_register), "eq"))
                if projected_register < 0:
                    lines.extend(store_value_regs_to_value_slot(func, projected_name, flag_register))
            return lines
        used = (indexed_kernel.value_is_used(indexed_dest_id) if indexed_kernel is not None
                else value_has_uses(func, dest))
        if not used:
            return lines
        lines.append(emitted_cset_line("w14", "eq"))
        if (indexed_dest_has_slot if indexed_kernel is not None else parsed_function_has_value_slot(func, dest)):
            lines.extend(emit_value_slot_base_address(func, dest, "x15"))
            lines.append(emitted_memory_instruction_line(mem_store_op(value_type), r_old, "x15"))
            _flag_type, flag_offset = aggregate_member_info(pair_type, (1,))
            lines.append(
                emitted_memory_instruction_line(
                    "strb",
                    "w14",
                    "x15",
                    flag_offset,
                )
            )
        return lines

    if kind_id == PARSED_INSTRUCTION_KIND_FENCE:
        return [emitted_fixed_instruction_line("dmb ish")]

    if kind_id == PARSED_INSTRUCTION_KIND_LOAD:
        if indexed_kernel is not None:
            load_record: CompilerInt4 = indexed_kernel.instruction_record(data)
            dest = indexed_kernel.value_name(indexed_dest_id)
            value_type_id = load_record.first
            value_type_header: CompilerInt4 = indexed_kernel.type_header(
                value_type_id
            )
            pointer_ref = load_record.third
            pointer_type = load_record.second
            if pointer_override_type >= 0:
                pointer_ref = pointer_override_ref
                pointer_type = pointer_override_type
            ptr_name = (
                indexed_kernel.value_name(pointer_ref)
                if pointer_ref >= 0
                else indexed_kernel.call_texts[-pointer_ref - 1]
            )
            if not indexed_dest_has_slot:
                return []
            if _indexed_scalar_type(value_type_header):
                result_register = allocated_scalar_register_indexed(
                    indexed_kernel, indexed_dest_id, value_type_id,
                )
                load_register = result_register if result_register >= 0 else 10
                alloca_type_id = (
                    indexed_kernel.alloca_type_id(load_record.third)
                    if load_record.third >= 0 and pointer_override_type < 0
                    else -1
                )
                storage_matches = alloca_type_id == value_type_id
                if alloca_type_id >= 0 and not storage_matches:
                    alloca_type_header_is_scalar = False
                    if type(indexed_kernel) is IndexedFunctionKernel:
                        alloca_type_header_scalar_id = alloca_type_id
                        alloca_type_header_is_scalar = _scalar_window_is_complete(
                            indexed_kernel.type_scalars, alloca_type_header_scalar_id, 12, 0
                        )
                        if alloca_type_header_is_scalar:
                            alloca_type_header_scalar = indexed_kernel.type_scalars.get_unchecked(
                                alloca_type_header_scalar_id * 12 + 0
                            )
                        else:
                            alloca_type_header: CompilerInt4 = indexed_kernel.type_header(alloca_type_header_scalar_id)
                    else:
                        alloca_type_header: CompilerInt4 = indexed_kernel.type_header(alloca_type_id)
                    storage_matches = (
                        (alloca_type_header_scalar if alloca_type_header_is_scalar else alloca_type_header.first) == TYPE_KIND_PTR
                        and value_type_header.first == TYPE_KIND_PTR
                    )
                if storage_matches:
                    lines = _indexed_scalar_slot_access(
                        indexed_kernel,
                        value_type_id,
                        indexed_kernel.alloca_offset(load_record.third),
                        load_register,
                        store=False,
                        func=func,
                    )
                else:
                    base_register = allocated_scalar_register_indexed(
                        indexed_kernel, pointer_ref, pointer_type,
                    )
                    lines = []
                    base_name = "x9"
                    page_symbol = ""
                    if (memory_index_ref < 0 and memory_offset == 0 and base_register < 0
                            and value_type_header.first in (TYPE_KIND_INT, TYPE_KIND_PTR)):
                        page_symbol = _page_access_symbol(
                            indexed_kernel, pointer_ref, _scalar_access_bytes(value_type_header), module_symbols,
                        )
                    if page_symbol:
                        lines.append(emitted_page_line("x9", page_symbol))
                    elif base_register >= 0:
                        base_name = reg_name_indexed(indexed_kernel, pointer_type, base_register)
                    else:
                        lines.extend(materialize_scalar_value_indexed(
                            func, indexed_kernel, ptr_name, pointer_type, 9,
                            module_symbols, value_id=pointer_ref,
                        ))
                    memory_op = _indexed_scalar_mem_load_op(value_type_header)
                    access_bytes = _scalar_access_bytes(value_type_header)
                    if page_symbol:
                        lines.append(emitted_pageoff_memory_line(
                            memory_op,
                            reg_name_indexed(indexed_kernel, value_type_id, load_register),
                            "x9", page_symbol,
                        ))
                    elif memory_index_ref >= 0:
                        lines.append(emitted_register_offset_memory_line(
                            memory_op,
                            reg_name_indexed(indexed_kernel, value_type_id, load_register),
                            base_name,
                            _register_index_name(indexed_kernel, memory_index_ref),
                            memory_index_shift,
                        ))
                    else:
                        if memory_offset < 0 or (access_bytes and memory_offset % access_bytes):
                            memory_op = _indexed_scalar_stack_load_op(value_type_header)
                        lines.append(
                            emitted_memory_instruction_line(
                                memory_op,
                                reg_name_indexed(indexed_kernel, value_type_id, load_register),
                                base_name,
                                memory_offset,
                            )
                        )
                if result_register >= 0:
                    # LDRB/LDRH already perform the narrow zero extension;
                    # the allocated value is ready without a move/mask chain.
                    return lines
                allocated_lines = commit_allocated_scalar_result_indexed(
                    func,
                    indexed_dest_id,
                    value_type_id,
                    reg_name_indexed(indexed_kernel, value_type_id, 10),
                )
                if allocated_lines is not None:
                    lines.extend(allocated_lines)
                else:
                    slot_id = indexed_kernel.value_slot_id(indexed_dest_id)
                    lines.extend(
                        _indexed_scalar_slot_access(
                            indexed_kernel,
                            value_type_id,
                            indexed_kernel.slot_offset(slot_id),
                            10,
                            store=True,
                            func=func,
                        )
                    )
                return lines
            value_type = indexed_kernel.type_desc(value_type_id)
        else:
            dest, value_type, _ptr_type, ptr_name = data
        if not (indexed_dest_has_slot if indexed_kernel is not None else parsed_function_has_value_slot(func, dest)):
            return []
        if (value_type.is_array or value_type.is_struct) and not value_has_uses(func, dest):
            return []
        if (value_type.is_array or value_type.is_struct) and not aggregate_fits_reg_abi(value_type):
            if (
                parsed_function_has_alloca_slot(func, ptr_name)
                and parsed_function_alloca_slot_type(func, ptr_name).describe()
                == value_type.describe()
            ):
                return copy_slot_to_slot_parts(
                    parsed_function_alloca_slot_offset(func, ptr_name),
                    value_type,
                    parsed_function_value_slot_offset(func, dest),
                    parsed_function_value_slot_type(func, dest),
                    func,
                )
            lines = materialize_pointer(func, ptr_name, 9, module_symbols)
            lines.extend(copy_address_to_value_slot("x9", func, dest))
            return lines
        lines: list[str] = []
        if (
            parsed_function_has_alloca_slot(func, ptr_name)
            and parsed_function_alloca_slot_type(func, ptr_name).describe()
            == value_type.describe()
        ):
            lines.extend(
                load_slot_to_value_regs_parts(
                    parsed_function_alloca_slot_offset(func, ptr_name),
                    value_type,
                    10,
                )
            )
        else:
            lines.extend(materialize_pointer(func, ptr_name, 9, module_symbols))
            lines.extend(load_value_from_address("x9", value_type, 10))
        allocated_lines = None
        if value_type.is_int or value_type.is_ptr:
            allocated_lines = commit_allocated_scalar_result(
                func, dest, value_type, reg_name(value_type, 10)
            )
        if allocated_lines is not None:
            lines.extend(allocated_lines)
        else:
            lines.extend(store_value_regs_to_value_slot(func, dest, 10))
        return lines

    return None


def emit_memory_instruction(
    func: ParsedFunction,
    kind: str,
    data: tuple,
    module_symbols: PreparedModuleSymbols,
    *,
    indexed_kernel: IndexedFunctionKernel | None = None,
    block_id: int = -1,
    instruction_index: int = -1,
    indexed_dest_id: int = -1,
) -> list[str] | None:
    """Legacy/text API; indexed consumers call the integer-ID entry."""
    kind_id = _PARSED_INSTRUCTION_KIND_IDS.get(kind)
    if kind_id is None:
        return None
    return emit_memory_instruction_by_id(
        func,
        kind_id,
        data,
        module_symbols,
        indexed_kernel=indexed_kernel,
        block_id=block_id,
        instruction_index=instruction_index,
        indexed_dest_id=indexed_dest_id,
    )
