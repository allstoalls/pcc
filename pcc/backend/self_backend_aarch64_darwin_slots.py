from __future__ import annotations

from .arm64_encode import encode_emitted_load_store_parts
from .self_backend_aarch64_fragments import AArch64EmissionFragments
from .self_backend_aarch64_darwin_abi import (
    abi_value_reg_names,
    fp_register_number,
    fp_register_prefix,
    aggregate_hfa_members,
    aggregate_reg_chunks,
    reg_name,
    reg_name_indexed,
)
from .self_backend_aarch64_darwin_mem import (
    emitted_addsub_immediate_line,
    emitted_branch_line,
    emitted_register_offset_memory_line,
    emitted_scalar_register_line,
    emitted_scalar_immediate_line,
    aggregate_copy_chunks,
    chunk_load_op,
    chunk_store_op,
    emitted_memory_instruction_line,
    emitted_move_register_line,
    emitted_movewide_instruction_line,
    mem_load_op,
    mem_store_op,
    stack_load_op,
    stack_store_op,
)
from .self_backend_aarch64_darwin_regs import (
    append_add_offset_parts,
    emit_add_offset,
    emit_const_to_reg,
    pick_scratch_gpr,
)
from .self_backend_aarch64_darwin_symbols import sanitize_label
from .self_backend_ir import (
    ParsedFunction,
    SlotInfo,
    TypeDesc,
    parsed_function_value_slot_id,
    parsed_function_value_slot_offset,
    parsed_function_value_slot_type,
)
from .self_backend_kernel import TYPE_KIND_INT
from .self_backend_value_arena import CompilerInt2, CompilerInt4


def _pick_copy_data_reg(
    src_addr_reg: str, dst_addr_reg: str, *, chunk_size: int
) -> str:
    candidates = ("x14", "x15", "x12", "x11", "x10", "x9")
    for reg in candidates:
        if reg != src_addr_reg and reg != dst_addr_reg:
            return reg if chunk_size > 4 else f"w{reg[1:]}"
    raise RuntimeError("no scratch register available for aggregate copy")


def _base_xreg(reg: str) -> str:
    return reg if reg.startswith("x") else f"x{reg[1:]}"


def _pick_temp_xreg(*forbidden: str) -> str:
    forbidden_x = {_base_xreg(reg) for reg in forbidden}
    for reg in ("x17", "x16", "x15", "x14", "x13", "x12", "x11", "x10", "x9"):
        if reg not in forbidden_x:
            return reg
    raise RuntimeError(
        "no scratch register available for aggregate chunk materialization"
    )


def _chunk_reg_alias(base_reg: str, chunk_size: int) -> str:
    return base_reg if chunk_size > 4 else f"w{base_reg[1:]}"


def _prepare_nonconflicting_addr_reg(
    addr_reg: str, regs: tuple[str, ...]
) -> tuple[list[str], str]:
    if all(_base_xreg(reg) != addr_reg for reg in regs):
        return [], addr_reg
    scratch = _pick_temp_xreg(addr_reg, *regs)
    return emit_add_offset(scratch, addr_reg, 0), scratch


def emit_slot_base_address_parts(offset: int, reg: str) -> list[str]:
    return emit_add_offset(reg, "x29", -offset)


def append_slot_base_address_parts(
    owner: AArch64EmissionFragments,
    fragment: CompilerInt2,
    offset: int,
    reg: str,
) -> None:
    append_add_offset_parts(owner, fragment, reg, "x29", -offset, None)


def emit_slot_base_address(slot: SlotInfo, reg: str) -> list[str]:
    return emit_slot_base_address_parts(slot.offset, reg)


def emit_value_slot_base_address(
    func: ParsedFunction, value_name: str, reg: str
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        return emit_slot_base_address_parts(
            func.indexed_kernel.slot_offset(slot_id), reg
        )
    return emit_slot_base_address_parts(
        parsed_function_value_slot_offset(func, value_name), reg
    )


def store_reg_to_slot_parts(
    reg: str, offset: int, value_type: TypeDesc
) -> list[str]:
    op = stack_store_op(value_type)
    if offset > 255:
        scratch = pick_scratch_gpr(reg)
        lines = emit_slot_base_address_parts(offset, scratch)
        lines.append(emitted_memory_instruction_line(op, reg, scratch))
        return lines
    return [emitted_memory_instruction_line(op, reg, "x29", -offset)]


def append_store_reg_to_slot_parts(
    owner: AArch64EmissionFragments,
    fragment: CompilerInt2,
    reg: str,
    offset: int,
    is_integer: bool,
    width: int,
) -> None:
    chunk_size = 8
    if is_integer and width <= 8:
        chunk_size = 1
    elif is_integer and width <= 16:
        chunk_size = 2
    op = chunk_store_op(chunk_size, stack=True)
    if chunk_size == 2:
        # This encoder does not yet own halfword native records. Reject at
        # its canonical boundary before publishing a large frame address.
        encode_emitted_load_store_parts(op, reg, "x29", 0)
    if offset > 255:
        scratch = pick_scratch_gpr(reg)
        append_slot_base_address_parts(owner, fragment, offset, scratch)
        owner.append_memory(fragment, op, reg, scratch)
        return
    owner.append_memory(fragment, op, reg, "x29", -offset)


def store_reg_to_slot(reg: str, slot: SlotInfo) -> list[str]:
    return store_reg_to_slot_parts(reg, slot.offset, slot.type)


def store_reg_to_value_slot(
    reg: str, func: ParsedFunction, value_name: str
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return store_reg_to_slot_parts(
            reg,
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
        )
    return store_reg_to_slot_parts(
        reg,
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
    )


def load_slot_to_reg_parts(
    offset: int, value_type: TypeDesc, reg: str
) -> list[str]:
    op = stack_load_op(value_type)
    if offset > 255:
        scratch = pick_scratch_gpr(reg)
        lines = emit_slot_base_address_parts(offset, scratch)
        lines.append(emitted_memory_instruction_line(op, reg, scratch))
        return lines
    return [emitted_memory_instruction_line(op, reg, "x29", -offset)]


def append_load_slot_to_reg_parts(
    owner: AArch64EmissionFragments,
    fragment: CompilerInt2,
    offset: int,
    is_integer: bool,
    width: int,
    reg: str,
) -> None:
    chunk_size = 8
    if is_integer and width <= 8:
        chunk_size = 1
    elif is_integer and width <= 16:
        chunk_size = 2
    op = chunk_load_op(chunk_size, stack=True)
    if chunk_size == 2:
        encode_emitted_load_store_parts(op, reg, "x29", 0)
    if offset > 255:
        scratch = pick_scratch_gpr(reg)
        append_slot_base_address_parts(owner, fragment, offset, scratch)
        owner.append_memory(fragment, op, reg, scratch)
        return
    owner.append_memory(fragment, op, reg, "x29", -offset)


def load_slot_to_reg(slot: SlotInfo, reg: str) -> list[str]:
    return load_slot_to_reg_parts(slot.offset, slot.type, reg)


def load_value_slot_to_reg(
    func: ParsedFunction, value_name: str, reg: str
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return load_slot_to_reg_parts(
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
            reg,
        )
    return load_slot_to_reg_parts(
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
        reg,
    )


def load_from_address(addr_reg: str, dest_reg: str, value_type: TypeDesc) -> list[str]:
    return [
        emitted_memory_instruction_line(
            mem_load_op(value_type), dest_reg, addr_reg
        )
    ]


def store_to_address(addr_reg: str, src_reg: str, value_type: TypeDesc) -> list[str]:
    return [
        emitted_memory_instruction_line(
            mem_store_op(value_type), src_reg, addr_reg
        )
    ]


#: A copy or a fill up to this many bytes is one instruction after another.
#: A longer one is a loop, so its code does not grow with the object.
IN_LINE_BYTES = 256


def _word_loop(
    func: ParsedFunction, size: int, index: str, data_reg: str, target: str, source: str = ""
) -> list[str]:
    """Move ``data_reg`` to ``target`` for every 8 bytes at ``index``, from the last to the first.

    With a ``source`` it is loaded from there each time. The body is written here,
    after the loop's head: a direct emission records an instruction when it is made.

    CBNZ leaves the flags of an earlier comparison alone.
    """
    func.platform_intrinsic_labels += 1
    label = "L_words_" + sanitize_label(func.name) + "_" + str(func.platform_intrinsic_labels)
    lines = emit_const_to_reg(TypeDesc("int", 64), index, size)
    lines.append(label + ":")
    lines.append(emitted_addsub_immediate_line("sub", index, index, 8))
    if source:
        lines.append(emitted_register_offset_memory_line("ldr", data_reg, source, index))
    lines.append(emitted_register_offset_memory_line("str", data_reg, target, index))
    lines.append(emitted_branch_line("cbnz", label, index))
    return lines


def copy_address_to_address(
    src_addr_reg: str, dst_addr_reg: str, size: int, func: ParsedFunction | None = None
) -> list[str]:
    """Copy ``size`` bytes. A long copy needs ``func``, which names its loop."""
    lines: list[str] = []
    # Both bases must survive every chunk, so an offset is never added to one
    # in place, and a large offset is materialized in the result register.
    data_reg = _pick_copy_data_reg(src_addr_reg, dst_addr_reg, chunk_size=8)
    dst_chunk_reg = _pick_temp_xreg(src_addr_reg, dst_addr_reg, data_reg)
    src_chunk_reg = _pick_temp_xreg(src_addr_reg, dst_addr_reg, dst_chunk_reg)
    looped = 0
    if func is not None and size > IN_LINE_BYTES:
        looped = size & ~7
        # src_chunk_reg may be the data register, so it cannot be the index.
        index = dst_chunk_reg
        base = dst_addr_reg
        if base == "sp":
            base = _pick_temp_xreg(src_addr_reg, data_reg, index)
            lines.append(emitted_move_register_line(base, "sp"))
        lines.extend(_word_loop(func, looped, index, data_reg, base, src_addr_reg))
    for offset, chunk_size in aggregate_copy_chunks(size - looped):
        offset += looped
        reg = _pick_copy_data_reg(src_addr_reg, dst_addr_reg, chunk_size=chunk_size)
        src_reg = src_addr_reg
        dst_reg = dst_addr_reg
        if offset:
            lines.extend(emit_add_offset(src_chunk_reg, src_addr_reg, offset, scratch_reg=src_chunk_reg))
            lines.extend(emit_add_offset(dst_chunk_reg, dst_addr_reg, offset, scratch_reg=dst_chunk_reg))
            src_reg = src_chunk_reg
            dst_reg = dst_chunk_reg
        lines.append(
            emitted_memory_instruction_line(
                chunk_load_op(chunk_size, stack=False), reg, src_reg
            )
        )
        lines.append(
            emitted_memory_instruction_line(
                chunk_store_op(chunk_size, stack=False), reg, dst_reg
            )
        )
    return lines


def copy_address_to_slot_parts(
    src_addr_reg: str, offset: int, value_type: TypeDesc, func: ParsedFunction | None = None
) -> list[str]:
    dst_addr_reg = "x14" if src_addr_reg == "x13" else "x13"
    lines = emit_slot_base_address_parts(offset, dst_addr_reg)
    lines.extend(
        copy_address_to_address(src_addr_reg, dst_addr_reg, value_type.slot_size, func)
    )
    return lines


def copy_address_to_slot(src_addr_reg: str, slot: SlotInfo) -> list[str]:
    return copy_address_to_slot_parts(src_addr_reg, slot.offset, slot.type)


def copy_address_to_value_slot(
    src_addr_reg: str, func: ParsedFunction, value_name: str
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return copy_address_to_slot_parts(
            src_addr_reg,
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
            func,
        )
    return copy_address_to_slot_parts(
        src_addr_reg,
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
        func,
    )


def copy_slot_to_address_parts(
    offset: int, value_type: TypeDesc, dst_addr_reg: str, func: ParsedFunction | None = None
) -> list[str]:
    lines = emit_slot_base_address_parts(offset, "x13")
    lines.extend(copy_address_to_address("x13", dst_addr_reg, value_type.slot_size, func))
    return lines


def copy_slot_to_address(slot: SlotInfo, dst_addr_reg: str) -> list[str]:
    return copy_slot_to_address_parts(slot.offset, slot.type, dst_addr_reg)


def copy_value_slot_to_address(
    func: ParsedFunction, value_name: str, dst_addr_reg: str
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return copy_slot_to_address_parts(
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
            dst_addr_reg,
            func,
        )
    return copy_slot_to_address_parts(
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
        dst_addr_reg,
        func,
    )


def copy_slot_to_slot_parts(
    src_offset: int,
    src_type: TypeDesc,
    dst_offset: int,
    dst_type: TypeDesc,
    func: ParsedFunction | None = None,
) -> list[str]:
    lines = emit_slot_base_address_parts(src_offset, "x12")
    lines.extend(emit_slot_base_address_parts(dst_offset, "x13"))
    lines.extend(copy_address_to_address("x12", "x13", src_type.slot_size, func))
    return lines


def copy_slot_to_slot(src_slot: SlotInfo, dst_slot: SlotInfo) -> list[str]:
    return copy_slot_to_slot_parts(
        src_slot.offset, src_slot.type, dst_slot.offset, dst_slot.type
    )


def copy_value_slot_to_value_slot(
    func: ParsedFunction, src_name: str, dst_name: str
) -> list[str]:
    if func.indexed_slot_projection:
        src_slot_id = parsed_function_value_slot_id(func, src_name)
        dst_slot_id = parsed_function_value_slot_id(func, dst_name)
        kernel = func.indexed_kernel
        return copy_slot_to_slot_parts(
            kernel.slot_offset(src_slot_id),
            kernel.type_desc(kernel.slot_type_id(src_slot_id)),
            kernel.slot_offset(dst_slot_id),
            kernel.type_desc(kernel.slot_type_id(dst_slot_id)),
            func,
        )
    return copy_slot_to_slot_parts(
        parsed_function_value_slot_offset(func, src_name),
        parsed_function_value_slot_type(func, src_name),
        parsed_function_value_slot_offset(func, dst_name),
        parsed_function_value_slot_type(func, dst_name),
        func,
    )


def zero_address(addr_reg: str, size: int, func: ParsedFunction | None = None) -> list[str]:
    """Clear ``size`` bytes. A long fill needs ``func``, which names its loop."""
    if size <= 0:
        return []
    zero_reg = "x14" if addr_reg != "x14" else "x15"
    lines = [emitted_movewide_instruction_line("movz", zero_reg, 0)]
    looped = 0
    if func is not None and size > IN_LINE_BYTES:
        looped = size & ~7
        index = _pick_temp_xreg(addr_reg, zero_reg, "x17")
        lines.extend(_word_loop(func, looped, index, zero_reg, addr_reg))
    for offset, chunk_size in aggregate_copy_chunks(size - looped):
        offset += looped
        reg = zero_reg if chunk_size > 4 else f"w{zero_reg[1:]}"
        target_reg = addr_reg
        if offset:
            # The default scratch register may be the one that holds the zero.
            target_reg = _pick_temp_xreg(addr_reg, zero_reg, "x17")
            lines.extend(emit_add_offset(target_reg, addr_reg, offset, scratch_reg=target_reg))
        lines.append(
            emitted_memory_instruction_line(
                chunk_store_op(chunk_size, stack=False), reg, target_reg
            )
        )
    return lines


def zero_slot_parts(offset: int, value_type: TypeDesc, func: ParsedFunction | None = None) -> list[str]:
    lines = emit_slot_base_address_parts(offset, "x15")
    lines.extend(zero_address("x15", value_type.slot_size, func))
    return lines


def zero_slot(slot: SlotInfo, func: ParsedFunction | None = None) -> list[str]:
    return zero_slot_parts(slot.offset, slot.type, func)


def zero_value_slot(func: ParsedFunction, value_name: str) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return zero_slot_parts(
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
            func,
        )
    return zero_slot_parts(
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
        func,
    )


def _store_aggregate_chunk_to_address(
    addr_reg: str,
    offset: int,
    src_reg: str,
    chunk_size: int,
) -> list[str]:
    lines: list[str] = []
    src_base = _base_xreg(src_reg)
    addr_scratch = _pick_temp_xreg(addr_reg, src_base)
    value_scratch = _pick_temp_xreg(addr_reg, src_base, addr_scratch)
    for sub_offset, sub_size in aggregate_copy_chunks(chunk_size):
        target_addr = addr_reg
        if offset + sub_offset:
            lines.extend(emit_add_offset(addr_scratch, addr_reg, offset + sub_offset))
            target_addr = addr_scratch
        store_reg = _chunk_reg_alias(src_base, sub_size)
        if sub_offset:
            lines.append(emitted_scalar_immediate_line('lsr', value_scratch, src_base, sub_offset * 8))
            store_reg = _chunk_reg_alias(value_scratch, sub_size)
        lines.append(
            emitted_memory_instruction_line(
                chunk_store_op(sub_size, stack=False), store_reg, target_addr
            )
        )
    return lines


def _load_aggregate_chunk_from_address(
    addr_reg: str,
    offset: int,
    dest_reg: str,
    chunk_size: int,
) -> list[str]:
    lines: list[str] = []
    dest_base = _base_xreg(dest_reg)
    acc_base = dest_base
    if dest_base == addr_reg:
        acc_base = _pick_temp_xreg(addr_reg)
    dest_alias = _chunk_reg_alias(acc_base, chunk_size)
    value_scratch = _pick_temp_xreg(addr_reg, dest_base, acc_base)
    merge_reg = value_scratch if chunk_size > 4 else f"w{value_scratch[1:]}"
    addr_scratch = _pick_temp_xreg(addr_reg, dest_base, acc_base, value_scratch)
    lines.append(emitted_movewide_instruction_line("movz", dest_alias, 0))
    for sub_offset, sub_size in aggregate_copy_chunks(chunk_size):
        source_addr = addr_reg
        if offset + sub_offset:
            lines.extend(emit_add_offset(addr_scratch, addr_reg, offset + sub_offset))
            source_addr = addr_scratch
        load_reg = _chunk_reg_alias(value_scratch, sub_size)
        lines.append(
            emitted_memory_instruction_line(
                chunk_load_op(sub_size, stack=False), load_reg, source_addr
            )
        )
        if sub_offset:
            lines.append(emitted_scalar_immediate_line('lsl', merge_reg, merge_reg, sub_offset * 8))
        lines.append(emitted_scalar_register_line('orr', dest_alias, dest_alias, merge_reg))
    if acc_base != dest_base:
        lines.append(
            emitted_move_register_line(
                _chunk_reg_alias(dest_base, chunk_size),
                dest_alias,
            )
        )
    return lines


def _hfa_value_memory_lines(
    value_type: TypeDesc,
    start_index: int,
    addr_reg: str,
    store: bool,
) -> list[str] | None:
    raw_hfa = aggregate_hfa_members(value_type)
    if not raw_hfa:
        return None
    hfa = list(raw_hfa)
    lines: list[str] = []
    index = 0
    while index < len(hfa):
        member_type, member_offset = hfa[index]
        prefix = fp_register_prefix(member_type.width)
        reg = f"{prefix}{fp_register_number(start_index + index)}"
        op = mem_store_op(member_type) if store else mem_load_op(member_type)
        lines.append(
            emitted_memory_instruction_line(op, reg, addr_reg, member_offset)
        )
        index += 1
    return lines


def store_value_regs_to_slot_parts(
    offset: int, value_type: TypeDesc, start_index: int
) -> list[str]:
    if not (value_type.is_array or value_type.is_struct):
        return store_reg_to_slot_parts(
            reg_name(value_type, start_index), offset, value_type
        )
    if aggregate_hfa_members(value_type):
        lines = emit_slot_base_address_parts(offset, "x15")
        lines.extend(_hfa_value_memory_lines(value_type, start_index, "x15", True))
        return lines
    chunks = aggregate_reg_chunks(value_type)
    regs = abi_value_reg_names(value_type, start_index)
    if offset > 255 or any(
        chunk_size not in (1, 2, 4, 8) for chunk_size in chunks
    ):
        lines = emit_slot_base_address_parts(offset, "x15")
        chunk_offset = 0
        for reg, chunk_size in zip(regs, chunks):
            if chunk_size in (1, 2, 4, 8):
                lines.append(
                    emitted_memory_instruction_line(
                        chunk_store_op(chunk_size, stack=False),
                        reg,
                        "x15",
                        chunk_offset,
                    )
                )
            else:
                lines.extend(
                    _store_aggregate_chunk_to_address(
                        "x15", chunk_offset, reg, chunk_size
                    )
                )
            chunk_offset += chunk_size
        return lines
    lines: list[str] = []
    stack_offset = offset
    for reg, chunk_size in zip(regs, chunks):
        lines.append(
            emitted_memory_instruction_line(
                chunk_store_op(chunk_size, stack=True),
                reg,
                "x29",
                -stack_offset,
            )
        )
        stack_offset -= chunk_size
    return lines


def store_value_regs_to_slot(slot: SlotInfo, start_index: int) -> list[str]:
    return store_value_regs_to_slot_parts(slot.offset, slot.type, start_index)


def store_value_regs_to_value_slot(
    func: ParsedFunction, value_name: str, start_index: int
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return store_value_regs_to_slot_parts(
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
            start_index,
        )
    return store_value_regs_to_slot_parts(
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
        start_index,
    )


def store_scalar_reg_to_value_slot_indexed(
    func: ParsedFunction,
    value_id: int,
    type_id: int,
    reg_index: int,
) -> list[str]:
    kernel = func.indexed_kernel
    slot_id = kernel.value_slot_id(value_id)
    if slot_id < 0:
        return []
    header: CompilerInt4 = kernel.type_header(type_id)
    if header.first == TYPE_KIND_INT and header.second <= 8:
        op = "sturb"
    elif header.first == TYPE_KIND_INT and header.second <= 16:
        op = "sturh"
    else:
        op = "stur"
    reg = reg_name_indexed(kernel, type_id, reg_index)
    offset = kernel.slot_offset(slot_id)
    if offset > 255:
        lines = emit_slot_base_address_parts(offset, "x15")
        lines.append(emitted_memory_instruction_line(op, reg, "x15"))
        return lines
    return [emitted_memory_instruction_line(op, reg, "x29", -offset)]


def load_slot_to_value_regs_parts(
    offset: int, value_type: TypeDesc, start_index: int
) -> list[str]:
    if not (value_type.is_array or value_type.is_struct):
        return load_slot_to_reg_parts(
            offset, value_type, reg_name(value_type, start_index)
        )
    if aggregate_hfa_members(value_type):
        lines = emit_slot_base_address_parts(offset, "x15")
        lines.extend(_hfa_value_memory_lines(value_type, start_index, "x15", False))
        return lines
    chunks = aggregate_reg_chunks(value_type)
    regs = abi_value_reg_names(value_type, start_index)
    if offset > 255 or any(
        chunk_size not in (1, 2, 4, 8) for chunk_size in chunks
    ):
        lines = emit_slot_base_address_parts(offset, "x15")
        chunk_offset = 0
        for reg, chunk_size in zip(regs, chunks):
            if chunk_size in (1, 2, 4, 8):
                lines.append(
                    emitted_memory_instruction_line(
                        chunk_load_op(chunk_size, stack=False),
                        reg,
                        "x15",
                        chunk_offset,
                    )
                )
            else:
                lines.extend(
                    _load_aggregate_chunk_from_address(
                        "x15", chunk_offset, reg, chunk_size
                    )
                )
            chunk_offset += chunk_size
        return lines
    lines: list[str] = []
    stack_offset = offset
    for reg, chunk_size in zip(regs, chunks):
        lines.append(
            emitted_memory_instruction_line(
                chunk_load_op(chunk_size, stack=True),
                reg,
                "x29",
                -stack_offset,
            )
        )
        stack_offset -= chunk_size
    return lines


def load_slot_to_value_regs(slot: SlotInfo, start_index: int) -> list[str]:
    return load_slot_to_value_regs_parts(slot.offset, slot.type, start_index)


def load_value_slot_to_value_regs(
    func: ParsedFunction, value_name: str, start_index: int
) -> list[str]:
    if func.indexed_slot_projection:
        slot_id = parsed_function_value_slot_id(func, value_name)
        kernel = func.indexed_kernel
        return load_slot_to_value_regs_parts(
            kernel.slot_offset(slot_id),
            kernel.type_desc(kernel.slot_type_id(slot_id)),
            start_index,
        )
    return load_slot_to_value_regs_parts(
        parsed_function_value_slot_offset(func, value_name),
        parsed_function_value_slot_type(func, value_name),
        start_index,
    )


def load_value_from_address(
    addr_reg: str, value_type: TypeDesc, start_index: int
) -> list[str]:
    if not (value_type.is_array or value_type.is_struct):
        return load_from_address(
            addr_reg, reg_name(value_type, start_index), value_type
        )
    hfa_lines = _hfa_value_memory_lines(value_type, start_index, addr_reg, False)
    if hfa_lines is not None:
        return hfa_lines
    regs = abi_value_reg_names(value_type, start_index)
    lines, base_addr_reg = _prepare_nonconflicting_addr_reg(addr_reg, regs)
    offset = 0
    for reg, chunk_size in zip(regs, aggregate_reg_chunks(value_type)):
        if chunk_size in (1, 2, 4, 8):
            lines.append(
                emitted_memory_instruction_line(
                    chunk_load_op(chunk_size, stack=False),
                    reg,
                    base_addr_reg,
                    offset,
                )
            )
        else:
            lines.extend(
                _load_aggregate_chunk_from_address(
                    base_addr_reg, offset, reg, chunk_size
                )
            )
        offset += chunk_size
    return lines


def store_value_to_address(
    addr_reg: str, value_type: TypeDesc, start_index: int
) -> list[str]:
    if not (value_type.is_array or value_type.is_struct):
        return store_to_address(addr_reg, reg_name(value_type, start_index), value_type)
    hfa_lines = _hfa_value_memory_lines(value_type, start_index, addr_reg, True)
    if hfa_lines is not None:
        return hfa_lines
    regs = abi_value_reg_names(value_type, start_index)
    lines, base_addr_reg = _prepare_nonconflicting_addr_reg(addr_reg, regs)
    offset = 0
    for reg, chunk_size in zip(regs, aggregate_reg_chunks(value_type)):
        if chunk_size in (1, 2, 4, 8):
            lines.append(
                emitted_memory_instruction_line(
                    chunk_store_op(chunk_size, stack=False),
                    reg,
                    base_addr_reg,
                    offset,
                )
            )
        else:
            lines.extend(
                _store_aggregate_chunk_to_address(
                    base_addr_reg, offset, reg, chunk_size
                )
            )
        offset += chunk_size
    return lines
