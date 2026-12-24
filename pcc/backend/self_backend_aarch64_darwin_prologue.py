from __future__ import annotations

from pcc.ir.optimization.text_tokens import global_name_counts

from . import BackendUnavailable
from .self_backend_target_match import is_aarch64_linux_triple
from .self_backend_aarch64_darwin_abi import (
    aggregate_passed_indirect,
    assign_abi_arg_regs,
    reg_name_indexed,
    stack_arg_offsets,
)
from .self_backend_aarch64_darwin_branch_protection import (
    branch_protection_enabled,
    prologue_sign_return_address,
)
from .self_backend_aarch64_darwin_calls import emit_fixed_stack_arg_load
from .self_backend_aarch64_darwin_mem import (
    emitted_fixed_instruction_line,
    emitted_frame_pair_line,
    emitted_move_register_line,
    emitted_memory_instruction_line,
)
from .self_backend_aarch64_darwin_regalloc import (
    allocate_aarch64_block_registers,
    commit_allocated_scalar_result_indexed,
    emit_callee_saved_frame,
)
from .self_backend_aarch64_darwin_slots import (
    copy_address_to_value_slot,
    store_reg_to_slot,
    store_reg_to_slot_parts,
    store_scalar_reg_to_value_slot_indexed,
    store_value_regs_to_value_slot,
)
from .self_backend_aarch64_darwin_regs import emit_add_offset
from .self_backend_aarch64_darwin_symbols import asm_symbol
from .self_backend_dynamic_alloca import (
    DYNAMIC_ALLOCA_INTRINSIC, STACK_RESTORE_INTRINSIC, STACK_SAVE_INTRINSIC,
)
from .self_backend_ir import (
    ParsedFunction,
    SlotInfo,
    parsed_function_has_value_slot,
)
from .self_backend_module_symbols import PreparedModuleSymbols
from .self_backend_kernel import (
    IndexedFunctionKernel,
    _scalar_window_is_complete,
    TYPE_KIND_FP,
    TYPE_KIND_INT,
    TYPE_KIND_PTR,
    get_indexed_function_kernel,
)


def function_uses_dynamic_alloca(func: ParsedFunction) -> bool:
    kernel = get_indexed_function_kernel(func)
    call_count = len(kernel.call_scalars) // 8
    call_id = 0
    while call_id < call_count:
        header = kernel.call_header(call_id)
        if not (header.third & 1):
            callee = kernel.call_texts[header.second]
            if (callee == DYNAMIC_ALLOCA_INTRINSIC or callee == STACK_SAVE_INTRINSIC
                    or callee == STACK_RESTORE_INTRINSIC):
                return True
        call_id += 1
    return False


def function_uses_darwin_tls(func: ParsedFunction, module_symbols: PreparedModuleSymbols) -> bool:
    """A TLS address can call dyld even when no call appears in the IR."""
    if (not module_symbols.thread_local_symbols
            or is_aarch64_linux_triple(module_symbols.target_triple)):
        return False
    kernel = get_indexed_function_kernel(func)
    for token in kernel.call_texts:
        if "@" not in token:
            continue
        for name in global_name_counts(token):
            if name in module_symbols.thread_local_symbols:
                return True
    return False


# Zeroing stores for frame alignment holes, by width in bytes.


def emit_function_prologue(
    func: ParsedFunction,
    module_symbols: PreparedModuleSymbols,
    *,
    registers_prepared: bool = False,
    padding=(),
    native_events=None,
) -> list[str]:
    from .definition_linkage import checked_function_definition_linkage
    linkage = checked_function_definition_linkage(func, module_symbols.target_triple)
    # Normal emission finalizes registers, physical slots and stackmaps as
    # one transaction before this prologue. Direct callers retain preparation.
    if not registers_prepared:
        allocate_aarch64_block_registers(func)
    # Darwin TLS materialization calls the TLV resolver and temporarily saves
    # LR. Even an otherwise frameless IR leaf therefore needs a protected
    # caller return address in its normal frame. Linux initial-exec TLS does
    # not call a resolver and keeps the existing leaf treatment.
    if (func.aarch64_frameless and branch_protection_enabled()
            and function_uses_darwin_tls(func, module_symbols)):
        func.aarch64_frameless = False
    # Source-debug builds keep an actual frame chain, including leaf calls.
    # Until full unwind programs cover every prologue/epilogue PC, omitting
    # a leaf frame makes the debugger's frame-pointer walk skip its caller.
    if (func.type_context is not None and func.type_context.debug_info is not None
            and func.name in func.type_context.debug_info.functions):
        func.aarch64_frameless = False
    symbol = asm_symbol(func.name, module_symbols)
    lines = []
    if native_events is None:
        lines.extend(["", ".p2align 2"])
        if func.is_global:
            lines.append(f".globl {symbol}")
        if linkage == "external_odr":
            lines.append(f".weak_definition {symbol}")
        lines.append(f"{symbol}:")
    else:
        from .self_backend_aarch64_fragments import (
            EMISSION_DIRECTIVE_P2ALIGN, EMISSION_DIRECTIVE_GLOBAL,
            EMISSION_DIRECTIVE_WEAK_DEFINITION,
        )
        native_events.append_empty()
        native_events.append_code_directive(EMISSION_DIRECTIVE_P2ALIGN, 2)
        if func.is_global:
            native_events.append_code_directive(EMISSION_DIRECTIVE_GLOBAL, symbol=symbol)
        if linkage == "external_odr":
            native_events.append_code_directive(EMISSION_DIRECTIVE_WEAK_DEFINITION, symbol=symbol)
        native_events.append_label(symbol)
    linux = is_aarch64_linux_triple(module_symbols.target_triple)
    func.platform_frame_extra = 192 if linux and func.is_vararg else 0
    if linux and func.name == "_start":
        if len(func.args) != 1 or not func.args[0].type.is_ptr or not func.ret_type.is_void:
            raise ValueError("Linux _start requires void (ptr initial_stack)")
        lines.append(emitted_move_register_line("x0", "sp"))
    if func.platform_frame_extra:
        func.aarch64_frameless = False
    func.aarch64_dynamic_stack = function_uses_dynamic_alloca(func)
    if func.aarch64_dynamic_stack:
        func.aarch64_frameless = False
        if func.platform_frame_extra:
            # The va_list register save area is addressed from SP.
            raise BackendUnavailable(
                f"self backend cannot combine a dynamic alloca with the Linux "
                f"variadic register save area in {func.name!r}"
            )
    # AArch64 branch protection (pac-ret + BTI). ``paciasp`` signs LR (x30) with
    # SP as the modifier *before* the frame save stores it, and doubles as a BTI
    # ``c`` landing pad for ``bl``/``blr`` callers. The matching ``autiasp`` is
    # emitted in the epilogue after LR is reloaded. See
    # ``self_backend_aarch64_darwin_branch_protection`` for the S-track rationale
    # (self backend must not depend on the LLVM path for CFI hardening).
    if func.aarch64_frameless:
        # No frame record and no stack: LR never leaves x30, so there is
        # nothing to sign; ``bti c`` keeps the indirect-call landing pad that
        # ``paciasp`` otherwise provides.
        if branch_protection_enabled():
            lines.append(emitted_fixed_instruction_line("bti c"))
    else:
        if branch_protection_enabled():
            lines.extend(prologue_sign_return_address(func))
        lines.extend(
            [
                emitted_frame_pair_line(False),
                emitted_move_register_line("x29", "sp"),
            ]
        )
        # Save before any argument is committed into a callee-saved register.
        lines.extend(emit_callee_saved_frame(func, False))
        # Alignment holes and the odd callee-saved pad stay as they are.
        # They were cleared for the tracing collectors' conservative stack
        # scans (a hole could hold an earlier activation's object); the one
        # collector roots compiled frames by their precise stack maps, and
        # the conservative stack roots and raw stack capture behind
        # pcc_thread_conservative_roots_enabled are never enabled
        # (pcc_thread_enable_conservative_roots has no caller). The clears
        # ran on every call: about 1000 stores per handler request.
    if func.platform_frame_extra:
        # Preserve incoming variadic registers before normal argument lowering.
        for index in range(8):
            lines.append(emitted_memory_instruction_line("str", "x" + str(index), "sp", index * 8, explicit_offset=True))
            lines.append(emitted_memory_instruction_line("str", "q" + str(index), "sp", 64 + index * 16, explicit_offset=True))
    kernel = get_indexed_function_kernel(func)
    if func.indexed_slot_projection and kernel.hidden_sret_slot_id >= 0:
        hidden_slot_id = kernel.hidden_sret_slot_id
        lines.extend(
            store_reg_to_slot_parts(
                "x8",
                kernel.slot_offset(hidden_slot_id),
                kernel.type_desc(kernel.slot_type_id(hidden_slot_id)),
            )
        )
    elif func.hidden_sret_slot is not None:
        lines.extend(store_reg_to_slot("x8", func.hidden_sret_slot))

    arg_types = [arg.type for arg in func.args]
    arg_regs = assign_abi_arg_regs(arg_types, linux=linux)
    stack_offsets = stack_arg_offsets(arg_types, arg_regs, linux=linux)
    for arg, regs, stack_offset in zip(func.args, arg_regs, stack_offsets):
        if not parsed_function_has_value_slot(func, arg.name):
            continue
        if not regs:
            assert stack_offset is not None
            lines.extend(emit_fixed_stack_arg_load(func, arg, stack_offset))
            continue
        if aggregate_passed_indirect(arg.type):
            lines.extend(copy_address_to_value_slot(regs[0], func, arg.name))
            continue
        if func.indexed_slot_projection:
            arg_value_id = kernel.value_id(arg.name)
            arg_type_id = kernel.value_type_id(arg_value_id)
            arg_header_is_scalar = False
            if type(kernel) is IndexedFunctionKernel:
                arg_header_scalar_id = arg_type_id
                arg_header_is_scalar = _scalar_window_is_complete(
                    kernel.type_scalars, arg_header_scalar_id, 12, 0
                )
                if arg_header_is_scalar:
                    arg_header_scalar = kernel.type_scalars.get_unchecked(
                        arg_header_scalar_id * 12 + 0
                    )
                else:
                    arg_header = kernel.type_header(arg_header_scalar_id)
            else:
                arg_header = kernel.type_header(arg_type_id)
            if (arg_header_scalar if arg_header_is_scalar else arg_header.first) in (
                TYPE_KIND_INT,
                TYPE_KIND_FP,
                TYPE_KIND_PTR,
            ):
                allocated_lines = commit_allocated_scalar_result_indexed(
                    func,
                    arg_value_id,
                    arg_type_id,
                    reg_name_indexed(kernel, arg_type_id, int(regs[0][1:])),
                )
                if allocated_lines is not None:
                    lines.extend(allocated_lines)
                    continue
                lines.extend(
                    store_scalar_reg_to_value_slot_indexed(
                        func,
                        arg_value_id,
                        arg_type_id,
                        int(regs[0][1:]),
                    )
                )
                continue
        lines.extend(
            store_value_regs_to_value_slot(func, arg.name, int(regs[0][1:]))
        )
    return lines
