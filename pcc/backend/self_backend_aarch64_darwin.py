from __future__ import annotations

import os
import sys

from pcc.unsafe import int_to_ptr, load_i64

"""Asm-first self backend bootstrap for AArch64 Darwin.

This backend consumes current LLVM IR text as a bootstrap input and lowers a
bounded but growing truthful subset to native AArch64 Darwin assembly.

Supported slice today:
- scalar integer types (`i1`, `i8`, `i16`, `i32`, `i64`)
- pointer scalars (`T*`, including pointer args/returns/local slots)
- `void` functions / calls / returns
- local `alloca`, `load`, `store`
- direct calls
- integer arithmetic / compares / branches / phi / simple loops
- scalar casts: `zext`, `sext`, `trunc`, `bitcast`, `ptrtoint`, `inttoptr`

Unsupported shapes still raise ``BackendUnavailable`` instead of guessing.
"""
from . import BackendUnavailable
from .indexed_phase_timing import begin_aarch64_prepare_progress, complete_aarch64_prepare_progress
from . import worker_phase_observer as _worker_phase_observer
from .arm64_asm_driver import (
    AArch64ModuleBuilder,
    StructuredAArch64Module,
    measure_text_layout,
    _measure_owned_text_layout,
)
from .arm64_encode import (
    EMITTED_INSTRUCTION_CALL,
    EMITTED_INSTRUCTION_FALLBACK,
    EMITTED_INSTRUCTION_MOVE,
    EMITTED_INSTRUCTION_SCALAR,
    EMITTED_INSTRUCTION_UNSCALED,
    EncodeError,
    STRUCTURED_FIXUP_BRANCH19,
    STRUCTURED_FIXUP_BRANCH14,
    STRUCTURED_FIXUP_BRANCH26,
    STRUCTURED_FIXUP_CALL,
    STRUCTURED_RELOCATION_PAGE21,
    STRUCTURED_RELOCATION_PAGEOFF12,
    STRUCTURED_RELOCATION_GOT_LOAD_PAGE21,
    STRUCTURED_RELOCATION_GOT_LOAD_PAGEOFF12,
    _validate_text_fixup_word,
    append_emitted_instruction_record,
    intern_emitted_symbol,
    lse_atomic_kind,
    validate_emitted_label_name,
)
from .code_profile import apply_function_order_profile
from .precise_stackmap import precise_stackmap_tables_enabled
from .self_backend_aarch64_darwin_abi import (
    aggregate_returned_indirect as _aggregate_returned_indirect,
    aggregate_returned_indirect_indexed as _aggregate_returned_indirect_indexed,
)
from .self_backend_aarch64_darwin_compute import (
    emit_compute_instruction_by_id as _compute_emit_instruction,
)
from .self_backend_aarch64_darwin_data import emit_globals as _emit_globals
from .self_backend_aarch64_darwin_flow import (
    plan_aarch64_canonical_error_fallthroughs,
)
from .self_backend_aarch64_darwin_memory import (
    adjacent_gep_memory_address,
    adjacent_gep_register_address,
    emit_memory_instruction_by_id as _memory_emit_instruction,
)
from .self_backend_aarch64_darwin_mem import (
    DIRECT_CALL_INSTRUCTION_PLACEHOLDER,
    DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER,
    DIRECT_INSTRUCTION_PLACEHOLDER,
    begin_direct_instruction_capture,
    borrow_direct_instruction_records,
    borrow_direct_instruction_symbol_names,
    borrow_direct_instruction_semantics, bind_direct_module_capture,
    end_direct_instruction_capture,
    direct_instruction_capture_active,
    require_direct_instruction_capture_idle,
)
from .self_backend_aarch64_darwin_symbols import (
    asm_symbol as _asm_symbol,
    asm_symbol_prevalidated,
    block_label as _block_label,
)
from .self_backend_aarch64_darwin_prologue import (
    emit_function_prologue as _prologue_emit_function_prologue,
)
from .self_backend_call_flags import CALL_FLAG_INDIRECT
from .self_backend_aarch64_darwin_tail_calls import (
    aarch64_tail_call_id_for_block,
    plan_aarch64_tail_calls,
    require_planned_tail_calls,
)
from .self_backend_aarch64_frame import compact_aarch64_frame, try_remap_owned_stack_map_plan
from .self_backend_aarch64_darwin_regalloc import (
    note_aarch64_reload_destinations,
    allocate_aarch64_block_registers,
)
from .self_backend_aarch64_darwin_terminators import (
    emit_branch_terminator as _terms_emit_branch_terminator,
    emit_cond_branch_terminator as _terms_emit_cond_branch_terminator,
    emit_cond_branch_terminator_indexed as _terms_emit_cond_branch_terminator_indexed,
    emit_epilogue as _terms_emit_epilogue,
    emit_tail_epilogue as _terms_emit_tail_epilogue,
    emit_inline_error_edge_indexed as _terms_emit_inline_error_edge_indexed,
    emit_inline_error_stub_indexed as _terms_emit_inline_error_stub_indexed,
    emit_switch_terminator as _terms_emit_switch_terminator,
    emit_switch_terminator_indexed as _terms_emit_switch_terminator_indexed,
    emit_unreachable_terminator as _terms_emit_unreachable_terminator,
)
from .self_backend_aarch64_darwin_returns import (
    emit_return_terminator as _rets_emit_return_terminator,
    emit_return_terminator_indexed as _rets_emit_return_terminator_indexed,
)
from .self_backend_emit import emit_function_blocks, emit_indexed_function_blocks
from .self_backend_dwarf import (
    DebugFunctionPlan, build_dwarf_sections, function_debug, has_source_debug,
    render_dwarf_sections,
)
from .self_backend_instruction_dispatch import (
    emit_instruction_dispatch_parts,
)
from .self_backend_kernel import IndexedFunctionKernel, get_indexed_function_kernel
from .self_backend_ir import (
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_ATOMICRMW,
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_BR,
    PARSED_INSTRUCTION_KIND_BR_COND,
    PARSED_INSTRUCTION_KIND_CALL,
    PARSED_INSTRUCTION_KIND_CAST,
    PARSED_INSTRUCTION_KIND_CMPXCHG,
    PARSED_INSTRUCTION_KIND_FENCE,
    PARSED_INSTRUCTION_KIND_GEP,
    PARSED_INSTRUCTION_KIND_ICMP,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_RET,
    PARSED_INSTRUCTION_KIND_RET_VOID,
    PARSED_INSTRUCTION_KIND_SELECT,
    PARSED_INSTRUCTION_KIND_STORE,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC,
    PARSED_INSTRUCTION_KIND_SWITCH,
    PARSED_INSTRUCTION_KIND_UNREACHABLE,
    PARSED_INSTRUCTION_KINDS,
    ParsedFunction,
    ParsedInstr,
    _PARSED_INSTRUCTION_KIND_IDS,
)
from .self_backend_module_symbols import PreparedModuleSymbols
from .self_backend_prepare import (
    PreparedSelfBackendModule,
    prepare_module_for_target,
    prepare_parsed_module_for_target,
)
from .self_backend_precise_stackmaps import (
    FunctionStackMapPlan,
    PackedPlannedSafepoints,
    build_aarch64_stack_map_section,
    build_function_stack_map_plan,
    build_stack_map_plans,
    unpublished_stack_map_plan,
    render_aarch64_stack_map_section,
)
from .self_backend_target_passes import (
    AARCH64_MEMORY_PAIR_BARRIER_BEGIN,
    AARCH64_MEMORY_PAIR_BARRIER_END,
    advance_aarch64_memory_pair_barrier,
    pair_adjacent_aarch64_64bit_memory_ops,
    plan_aarch64_madd_fusions,
    require_closed_aarch64_memory_pair_barrier,
    run_self_target_memory_pass_pipeline,
)
from .self_backend_target_match import is_aarch64_darwin_triple, is_aarch64_linux_triple
from .self_backend_terminator_dispatch import emit_terminator_dispatch
from .self_backend_value_arena import (
    CompilerInt2,
    CompilerInt4,
    CompilerIntArena,
    CompilerRecordSpanArena,
)
from .self_backend_aarch64_fragments import (
    AArch64EmissionFragments,
    EMISSION_RECORD_LABEL,
    EMISSION_RECORD_MEMORY_PAIR_BARRIER,
    EMISSION_RECORD_EMPTY,
    EMISSION_RECORD_DIRECTIVE,
    EMISSION_DIRECTIVE_P2ALIGN,
    EMISSION_DIRECTIVE_GLOBAL,
    EMISSION_DIRECTIVE_PRIVATE_EXTERN,
    EMISSION_DIRECTIVE_WEAK_DEFINITION,
    EMISSION_DIRECTIVE_TEXT_SECTION,
    EMISSION_DIRECTIVE_METADATA,
    EMISSION_DIRECTIVE_SUBSECTIONS,
)
from .self_backend_aarch64_semantics import (
    TOKEN_SYMBOL, append_semantic_instruction, append_semantic_event,
    append_copied_semantic_instruction, AArch64InstructionSemantics,
    FORM_CANONICAL, OPCODE_NAMES,
)
from .self_backend_aarch64_darwin_tlv import elide_dead_tlv_resolver_saves

_MODULE_SYMBOLS = PreparedModuleSymbols(
    internal_prefix="",
    defined_symbols=frozenset(),
    internal_symbols=frozenset(),
    thread_local_symbols=frozenset(),
)


def _owned_publish_semantics_can_retire(sink, phase_timing) -> bool:
    # The production driver consumes this private sink even when publication
    # fails. Public sinks and observable timing callbacks keep their owners.
    from .self_backend_aarch64_typed_peepholes import _owned_timer_is_canonical
    from .self_backend_aarch64_semantics import AArch64InstructionSemantics
    if not _owned_timer_is_canonical(phase_timing):
        return False
    if type(sink) is not _NativeAArch64Emission or type(sink.builder) is not AArch64ModuleBuilder:
        return False
    if type(sink.fragments) is not AArch64EmissionFragments:
        return False
    semantics = sink.fragments.semantics
    if type(semantics) is not AArch64InstructionSemantics:
        return False
    for arena in (semantics.headers, semantics.tokens):
        if type(arena) is not CompilerIntArena or arena._address != 0:
            return False
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import is_packed_host_lane
            if is_packed_host_lane(arena._values):
                continue
        if type(arena._values) is not list:
            return False
        # Releasing user-defined integer subclasses can run finalizers. This
        # bounded host-only scan excludes that observable lifecycle change.
        for value in arena._values:
            if type(value) is not int:
                return False
    return True


from .self_backend_aarch64_typed_peepholes import _SpanOwnerTransfer, _PeepholeBoundaryRetirement


class _NativeAArch64Emission:
    """One module emission scope over the canonical incremental assembler.

    Unoptimized emission retains the incremental per-function route.
    Optimized emission records one complete module event sequence and one
    packed provenance owner, retires transient function captures after copying,
    then runs all target passes before replay and final layout. No instruction
    text is retained or parsed on that route; peak memory still needs CI proof.
    """

    def __init__(self, *, optimize: bool = False, owned_stack_windows: bool = False) -> None:
        self._owned_stack_windows = owned_stack_windows
        self._owns_window_mask: bool = False
        self._shared_direct_capture: bool = False
        # Only the private driver can defer its module span. Public spans
        # must remain observable after each append, including on failure.
        self._defer_module_span: bool = False
        self._capture_ranges: bool = False
        self._span_owner_transfer: _SpanOwnerTransfer | None = None
        self._peephole_boundary_retirement: _PeepholeBoundaryRetirement | None = None
        direct_semantics = borrow_direct_instruction_semantics() if optimize else None
        self.symbol_names: list[str] = []
        self.symbol_ids: dict[str, int] = {}
        self.builder = AArch64ModuleBuilder(self.symbol_names)
        self.direct_records: CompilerIntArena = borrow_direct_instruction_records()
        self.direct_symbols: list[str] = borrow_direct_instruction_symbol_names()
        try:
            self.scratch: CompilerIntArena = CompilerIntArena()
            try:
                self.fragments: AArch64EmissionFragments = AArch64EmissionFragments(capture_semantics=optimize)
                if (optimize and owned_stack_windows and sys.implementation.name == "cpython"
                        and self.fragments.semantics is not None
                        and not self.fragments.semantics.verify_each):
                    self.fragments.spans.host_tail_runs = True
            except Exception:
                self.scratch.close()
                raise
        except Exception:
            self.builder.close()
            raise
        self.direct_index: int = 0
        self.structured_count: int = 0
        self.direct_count: int = 0
        self.unscaled_count: int = 0
        self.move_count: int = 0
        self.call_count: int = 0
        self.barrier_depth: int = 0
        self.fragment_record_count: int = 0
        self.fallback_lines: list[str] = []
        self.collecting_optimized: bool = optimize
        try:
            self.module_span: CompilerInt2 = self.fragments.new_fragment() if optimize else CompilerInt2(-1, 0)
        except Exception:
            self.close()
            raise
        self.direct_semantics = direct_semantics
        self.metadata_lines: list[str] = []
        self.metadata_prefix_open: bool = optimize
        # Imported names are live module bindings under pcc1; read them once
        # per emission scope instead of on every emitted line (a third of
        # append's samples).
        self._family_fallback = EMITTED_INSTRUCTION_FALLBACK
        self._direct_placeholder = DIRECT_INSTRUCTION_PLACEHOLDER
        self._direct_call_placeholder = DIRECT_CALL_INSTRUCTION_PLACEHOLDER
        self._direct_indirect_call_placeholder = DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER
        self._family_call = EMITTED_INSTRUCTION_CALL
        self._fixup_call = STRUCTURED_FIXUP_CALL
        self._barrier_begin = AARCH64_MEMORY_PAIR_BARRIER_BEGIN
        self._barrier_end = AARCH64_MEMORY_PAIR_BARRIER_END
        self._family_unscaled = EMITTED_INSTRUCTION_UNSCALED
        self._family_move = EMITTED_INSTRUCTION_MOVE
        self._family_scalar = EMITTED_INSTRUCTION_SCALAR

    def close(self) -> None:
        if self._peephole_boundary_retirement is not None:
            self._peephole_boundary_retirement.revoke()
        if self._span_owner_transfer is not None:
            self._span_owner_transfer.revoke()
        self.builder.close()
        self.scratch.close()
        self.fragments.close()

    def _capture_event(self, event: CompilerInt4) -> None:
        semantics = self.fragments.semantics
        if semantics is None:
            raise BackendUnavailable("optimized AArch64 semantics owner is missing")
        if self._defer_module_span:
            append_semantic_event(self.fragments, semantics, self.module_span, event, self.scratch)
        else:
            append_semantic_event(self.fragments, semantics, self.module_span, event)
        if event.second == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
            self.barrier_depth = advance_aarch64_memory_pair_barrier(self.barrier_depth, event.first == 1)

    def append_empty(self) -> None:
        if self.collecting_optimized:
            self._capture_event(CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1))

    def append_label(self, name: str) -> None:
        if not self.collecting_optimized:
            self.builder.append_label(name)
            return
        validate_emitted_label_name(name)
        symbol_id = intern_emitted_symbol(name, self.fragments.symbol_ids, self.fragments.symbol_names)
        self._capture_event(CompilerInt4(symbol_id, EMISSION_RECORD_LABEL, 0, -1))

    def append_code_directive(self, kind: int, argument: int = 0, symbol: str = "") -> None:
        if not self.collecting_optimized:
            raise BackendUnavailable("typed code directive requires optimized event capture")
        symbol_id = -1
        if symbol:
            validate_emitted_label_name(symbol)
            symbol_id = intern_emitted_symbol(symbol, self.fragments.symbol_ids, self.fragments.symbol_names)
        self._capture_event(CompilerInt4(kind, EMISSION_RECORD_DIRECTIVE, argument, symbol_id))
        if kind == EMISSION_DIRECTIVE_TEXT_SECTION:
            self.metadata_prefix_open = False

    def extend_metadata(self, lines: list[str]) -> None:
        if not self.collecting_optimized:
            self.extend(lines)
            return
        if not self.metadata_prefix_open:
            raise BackendUnavailable("global/data metadata cannot enter the code event stream")
        # Only the existing owned global/data prefix enters this boundary.
        # Never disguise a machine instruction or text-section data as metadata.
        allowed = (
            ".section", ".p2align", ".globl", ".private_extern", ".weak_definition",
            ".quad", ".long", ".short", ".byte", ".space", ".float", ".double",
            ".ascii", ".asciz", ".subsections_via_symbols",
        )
        for line in lines:
            if not line:
                self.append_empty()
            elif line.endswith(":") and not line.startswith((" ", ".")):
                self.append_label(line[:-1])
            else:
                # A global initializer is one original optimizer event even
                # when it contains several data directives. Validate each
                # adapter line but retain that single event position.
                for part in line.splitlines():
                    directive = part.split(None, 1)[0] if part.strip() else ""
                    unsupported_metadata = bool(directive) and directive not in allowed
                    if part.startswith(".") and part.endswith(":"):
                        # ELF data symbols keep their leading dot. Validate
                        # the ordinary symbol tail, then retain this metadata
                        # event for the existing section driver's label path.
                        # Do not widen the typed code-label/operand grammar.
                        unsupported_metadata = True
                        try:
                            validate_emitted_label_name(part[1:-1])
                        except EncodeError:
                            pass
                        else:
                            unsupported_metadata = False
                    # Raise outside the validator's except suite: retaining
                    # its unbounded label error as __context__ would leak it.
                    if unsupported_metadata:
                        # Clip before repr: initializers may be large and
                        # rejected text must not inject control characters.
                        raise BackendUnavailable(
                            "instruction or unsupported directive in metadata adapter: "
                            f"token_prefix={directive[:64]!r}, "
                            f"line_prefix={part[:160]!r}"
                        )
                    if directive == ".section":
                        section_name = "".join(part.split()[1:])
                        if section_name.startswith("__TEXT,__text"):
                            raise BackendUnavailable("code section cannot enter metadata adapter")
                index = len(self.metadata_lines)
                self.metadata_lines.append(line)
                self._capture_event(CompilerInt4(EMISSION_DIRECTIVE_METADATA, EMISSION_RECORD_DIRECTIVE, index, -1))


    def _bind_shared_direct_capture(self) -> None:
        if (not self.collecting_optimized or self.direct_semantics is None
                or self.fragments.semantics is None or self._shared_direct_capture):
            raise BackendUnavailable("optimized direct module capture is unavailable")
        fragments = self.fragments
        bind_direct_module_capture(
            fragments.records, fragments.semantics, fragments.symbol_names, fragments.symbol_ids,
        )
        self._shared_direct_capture = True

    def _publish_shared_direct(self, line: str) -> None:
        if self.direct_index >= self.direct_records._length:
            raise BackendUnavailable("direct instruction transport is truncated")
        record_id = self.direct_records.get_unchecked(self.direct_index)
        fragments = self.fragments
        records = fragments.records
        if record_id < 0 or record_id >= records._length // 4:
            raise BackendUnavailable("emission fragment record ID is invalid")
        family = records.get_unchecked(record_id * 4 + 1)
        if line == DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER:
            _require_indirect_call_record(records.get4_unchecked(record_id))
        if (line == DIRECT_CALL_INSTRUCTION_PLACEHOLDER) != (family == EMITTED_INSTRUCTION_CALL):
            raise BackendUnavailable("direct call marker does not match record family")
        if self._defer_module_span:
            self.scratch.append(record_id)
        else:
            fragments.append_existing_record_id(self.module_span, record_id)
        self.direct_index += 1

    def _capture_range(self, parts: list[str], start: int, stop: int) -> None:
        """Consume the pending instruction IDs in event order, without slicing."""
        pending = self.direct_records
        records = self.fragments.records
        selected = self.scratch
        direct = self._direct_placeholder
        call = self._direct_call_placeholder
        indirect = self._direct_indirect_call_placeholder
        call_family = self._family_call
        if sys.implementation.name == "cpython":
            host_ids = getattr(self.fragments, "_private_module_ids", None)
        index = start
        while index < stop:
            raw = parts[index]
            if raw == direct or raw == call or raw == indirect:
                position = self.direct_index
                if position >= pending._length:
                    raise BackendUnavailable("direct instruction transport is truncated")
                record_id = pending.get_unchecked(position)
                if record_id < 0 or record_id >= records._length // 4:
                    raise BackendUnavailable("emission fragment record ID is invalid")
                if raw == indirect:
                    _require_indirect_call_record(records.get4_unchecked(record_id))
                if (raw == call) != (records.get_unchecked(record_id * 4 + 1) == call_family):
                    raise BackendUnavailable("direct call marker does not match record family")
                if sys.implementation.name == "cpython":
                    if host_ids is not None:
                        host_ids.append(record_id)
                    else:
                        selected.append(record_id)
                else:
                    selected.append(record_id)
                self.direct_index = position + 1
            elif "\n" in raw or "\r" in raw:
                for line in raw.splitlines():
                    self.append(line)
            else:
                self.append(raw)
            index += 1

    def _commit_module_span(self) -> None:
        if (self.direct_index or self.direct_records._length
                or self.fragments.spans.length(self.module_span)):
            raise BackendUnavailable("private module span has pending records or a published root")
        # The first pass must still validate the run and its window mask.
        self.fragments.spans.append_ids(self.module_span, self.scratch)
        self.scratch.clear()
        self._defer_module_span = False


    def _capture_direct_host(self, line: str) -> bool:
        """Copy the next direct instruction as integers on the CPython host.

        The isel appended it to the direct owner through append_header, which
        validated its operands, so the copy re-interns symbol IDs and appends
        the same integers without per-operand records or a second operand
        walk (append_copied_semantic_instruction). False leaves every other
        case, PCC_DEBUG_AARCH64_VERIFY_EACH and every error to the checked
        copy in _capture_line.
        """
        source = self.direct_semantics
        fragments = self.fragments
        target = fragments.semantics
        records = self.direct_records
        if (type(source) is not AArch64InstructionSemantics
                or type(target) is not AArch64InstructionSemantics
                or source.verify_each or target.verify_each or source.closed
                or records._address != 0 or source.headers._address != 0
                or source.tokens._address != 0 or type(records._values) is not list
                or type(source.headers._values) is not list or type(source.tokens._values) is not list):
            return False
        index = self.direct_index
        offset = index * 4
        if (offset + 4 > records._length or offset + 4 > source.headers._length
                or source.headers._length % 4 or source.tokens._length % 4):
            return False
        values = records._values
        word, family, kind, symbol_id = values[offset], values[offset + 1], values[offset + 2], values[offset + 3]
        headers = source.headers._values
        opcode, form, first_token, count = headers[offset], headers[offset + 1], headers[offset + 2], headers[offset + 3]
        if (opcode <= 0 or opcode >= len(OPCODE_NAMES) or form != FORM_CANONICAL
                or first_token < 0 or count < 0 or (first_token + count) * 4 > source.tokens._length):
            return False
        if line == DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER:
            _require_indirect_call_record(CompilerInt4(word, family, kind, symbol_id))
        if (line == DIRECT_CALL_INSTRUCTION_PLACEHOLDER) != (family == EMITTED_INSTRUCTION_CALL):
            raise BackendUnavailable("direct call marker does not match record family")
        if family == EMITTED_INSTRUCTION_CALL:
            word, kind = 0x94000000, STRUCTURED_FIXUP_CALL
        direct_symbols = self.direct_symbols
        if kind != 0:
            if symbol_id < 0 or symbol_id >= len(direct_symbols):
                raise BackendUnavailable("direct instruction relocation symbol is invalid")
            symbol_id = intern_emitted_symbol(direct_symbols[symbol_id], fragments.symbol_ids, fragments.symbol_names)
        tokens = source.tokens._values[first_token * 4:(first_token + count) * 4]
        position = 0
        while position < len(tokens):
            if tokens[position] == TOKEN_SYMBOL:
                symbol = tokens[position + 1]
                if symbol < 0 or symbol >= len(direct_symbols):
                    raise BackendUnavailable("direct semantic symbol is invalid")
                tokens[position + 1] = intern_emitted_symbol(direct_symbols[symbol], fragments.symbol_ids, fragments.symbol_names)
            position += 4
        append_copied_semantic_instruction(
            fragments, target, self.module_span,
            CompilerInt4(word, family, kind, symbol_id), opcode, form, tokens,
        )
        self.direct_index += 1
        return True

    def _capture_line(self, line: str) -> None:
        if line in (DIRECT_INSTRUCTION_PLACEHOLDER, DIRECT_CALL_INSTRUCTION_PLACEHOLDER, DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER):
            if self.direct_semantics is None or self.fragments.semantics is None:
                raise BackendUnavailable("optimized instruction provenance is missing")
            if self._shared_direct_capture:
                self._publish_shared_direct(line)
                return
            if self._capture_direct_host(line):
                return
            if self.direct_index * 4 >= len(self.direct_records):
                raise BackendUnavailable("direct instruction transport is truncated")
            record: CompilerInt4 = self.direct_records.get4_unchecked(self.direct_index)
            header: CompilerInt4 = self.direct_semantics.require_header(self.direct_index)
            if line == DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER:
                _require_indirect_call_record(record)
            if (line == DIRECT_CALL_INSTRUCTION_PLACEHOLDER) != (record.second == EMITTED_INSTRUCTION_CALL):
                raise BackendUnavailable("direct call marker does not match record family")
            word, family, kind, symbol_id = record.first, record.second, record.third, record.fourth
            if family == EMITTED_INSTRUCTION_CALL:
                word, kind = 0x94000000, STRUCTURED_FIXUP_CALL
            if kind != 0:
                if symbol_id < 0 or symbol_id >= len(self.direct_symbols):
                    raise BackendUnavailable("direct instruction relocation symbol is invalid")
                symbol_id = intern_emitted_symbol(self.direct_symbols[symbol_id], self.fragments.symbol_ids, self.fragments.symbol_names)
            operands = []
            index = 0
            while index < header.fourth:
                token: CompilerInt4 = self.direct_semantics.operand(self.direct_index, index)
                if token.first == TOKEN_SYMBOL:
                    if token.second < 0 or token.second >= len(self.direct_symbols):
                        raise BackendUnavailable("direct semantic symbol is invalid")
                    target = intern_emitted_symbol(self.direct_symbols[token.second], self.fragments.symbol_ids, self.fragments.symbol_names)
                    token = CompilerInt4(token.first, target, token.third, token.fourth)
                operands.append(token)
                index += 1
            append_semantic_instruction(
                self.fragments, self.fragments.semantics, self.module_span,
                CompilerInt4(word, family, kind, symbol_id), header.first, header.second, operands,
            )
            self.direct_index += 1
            return
        if line == AARCH64_MEMORY_PAIR_BARRIER_BEGIN or line == AARCH64_MEMORY_PAIR_BARRIER_END:
            self._capture_event(CompilerInt4(1 if line == AARCH64_MEMORY_PAIR_BARRIER_BEGIN else 0, EMISSION_RECORD_MEMORY_PAIR_BARRIER, 0, -1))
            return
        if not line:
            self.append_empty()
            return
        if line.endswith(":") and not line.startswith((" ", ".")):
            self.append_label(line[:-1])
            return
        raise BackendUnavailable("optimized native instruction lacks typed producer provenance")

    def finish_optimized_instructions(self, metadata_labels, cold_fallthrough_edges, phase_timing=None) -> None:
        if phase_timing is not None:
            prepare_progress = begin_aarch64_prepare_progress(phase_timing, "typed_prepare")
        from .self_backend_aarch64_typed_peepholes import _run_aarch64_typed_peepholes, run_aarch64_typed_peepholes, _owned_timer_is_canonical, _observe_peephole_boundary_permission, _retire_owned_peephole_span
        from .self_backend_aarch64_typed_cfg import run_aarch64_typed_cfg_passes
        from .self_backend_aarch64_window_mask import NecessaryWindowMask
        from .self_backend_aarch64_typed_peepholes import _observe_window_mask
        cfg_midpoint_retirement: _PeepholeBoundaryRetirement | None = None
        window_mask: NecessaryWindowMask | None = None
        try:
            boundary_retirement = self._peephole_boundary_retirement
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            if not self.collecting_optimized or self.fragments.semantics is None:
                raise BackendUnavailable("optimized module capture is not active")
            if self._defer_module_span:
                self._commit_module_span()
            if self._span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
                self._span_owner_transfer.revoke()
            if phase_timing is not None:
                complete_aarch64_prepare_progress(phase_timing, "typed_prepare", prepare_progress)
                _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
                started = phase_timing.begin_backend_finalize("typed_validate")
                _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            if self._span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
                self._span_owner_transfer.revoke()
            require_closed_aarch64_memory_pair_barrier(self.barrier_depth)
            self.fragments.semantics.require_complete(self.fragments.records, len(self.fragments.symbol_names))
            if self._span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
                self._span_owner_transfer.revoke()
            if phase_timing is not None:
                _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
                phase_timing.complete_backend_finalize("typed_validate", started)
                _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            if self._owns_window_mask and not self.fragments.semantics.verify_each:
                window_mask = _observe_window_mask(NecessaryWindowMask(), phase_timing)
            if self._owned_stack_windows:
                if window_mask is not None:
                    span = _run_aarch64_typed_peepholes(
                        self.fragments, self.fragments.semantics, self.module_span,
                        phase_timing=phase_timing, owned_stack_windows=True,
                        span_owner_transfer=self._span_owner_transfer,
                        boundary_retirement=boundary_retirement, window_mask=window_mask,
                    )
                else:
                    span = _run_aarch64_typed_peepholes(
                        self.fragments, self.fragments.semantics, self.module_span,
                        phase_timing=phase_timing, owned_stack_windows=True,
                        span_owner_transfer=self._span_owner_transfer,
                        boundary_retirement=boundary_retirement,
                    )
            elif window_mask is not None:
                span = _run_aarch64_typed_peepholes(
                    self.fragments, self.fragments.semantics, self.module_span,
                    phase_timing=phase_timing, window_mask=window_mask,
                )
            else:
                span = run_aarch64_typed_peepholes(
                    self.fragments, self.fragments.semantics, self.module_span,
                    phase_timing=phase_timing,
                )
            prior_generation = -1
            if (boundary_retirement is not None and boundary_retirement.valid
                    and type(self.fragments.spans) is CompilerRecordSpanArena):
                current_generation = self.fragments.spans.generation
                if type(current_generation) is int:
                    prior_generation = current_generation
            span = _retire_owned_peephole_span(
                self.fragments, span, boundary_retirement, phase_timing,
            )
            # Only a successful private peephole retirement can grant the
            # next boundary. Public sinks, an earlier observer revocation,
            # and malformed/no-history fallbacks receive no CFG authority.
            if (prior_generation >= 1
                    and type(self.fragments.spans) is CompilerRecordSpanArena
                    and self.fragments.spans.generation == prior_generation + 1
                    and _owned_timer_is_canonical(phase_timing)):
                cfg_midpoint_retirement = _PeepholeBoundaryRetirement(self.fragments)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            if window_mask is not None:
                span = run_aarch64_typed_cfg_passes(
                    self.fragments, self.fragments.semantics, span, metadata_labels,
                    cold_fallthrough_edges, phase_timing=phase_timing,
                    _midpoint_retirement=cfg_midpoint_retirement, _window_mask=window_mask,
                )
            elif cfg_midpoint_retirement is None:
                span = run_aarch64_typed_cfg_passes(
                    self.fragments, self.fragments.semantics, span, metadata_labels,
                    cold_fallthrough_edges, phase_timing=phase_timing,
                )
            else:
                span = run_aarch64_typed_cfg_passes(
                    self.fragments, self.fragments.semantics, span, metadata_labels,
                    cold_fallthrough_edges, phase_timing=phase_timing,
                    _midpoint_retirement=cfg_midpoint_retirement,
                )
            if phase_timing is not None:
                started = phase_timing.begin_backend_finalize("typed_publish")
            self.collecting_optimized = False
            if sys.implementation.name == "cpython":
                from .self_backend_aarch64_host_flat_sequence import seal_flat_publication
                seal_flat_publication(span)
            if self._owned_stack_windows and _owned_publish_semantics_can_retire(self, phase_timing):
                self.fragments.semantics.close()
            self.publish_fragment(span)
            if sys.implementation.name == "cpython":
                from .self_backend_aarch64_host_flat_sequence import close_flat_publication
                close_flat_publication(span)
            require_closed_aarch64_memory_pair_barrier(self.barrier_depth)
            # The builder now owns words, fixups and symbols. Retire module
            # provenance storage before final layout and PC-based metadata allocate.
            self.fragments.close()
            self.metadata_lines.clear()
            if phase_timing is not None:
                phase_timing.complete_backend_finalize("typed_publish", started)
        finally:
            if cfg_midpoint_retirement is not None:
                cfg_midpoint_retirement.revoke()
            if self._peephole_boundary_retirement is not None:
                self._peephole_boundary_retirement.revoke()
            if self._span_owner_transfer is not None:
                self._span_owner_transfer.revoke()
    def _publish_directive(self, record: CompilerInt4) -> None:
        kind = record.first
        if kind == EMISSION_DIRECTIVE_TEXT_SECTION and record.third == 0 and record.fourth == -1:
            self.builder.begin_text_section()
        elif kind == EMISSION_DIRECTIVE_P2ALIGN and record.fourth == -1:
            self.builder.append_text_alignment(record.third)
        elif kind in (EMISSION_DIRECTIVE_GLOBAL, EMISSION_DIRECTIVE_PRIVATE_EXTERN, EMISSION_DIRECTIVE_WEAK_DEFINITION):
            if record.third != 0 or record.fourth < 0 or record.fourth >= len(self.fragments.symbol_names):
                raise BackendUnavailable("typed visibility event is invalid")
            name = self.fragments.symbol_names[record.fourth]
            visibility = "global"
            if kind == EMISSION_DIRECTIVE_PRIVATE_EXTERN:
                visibility = "private_extern"
            elif kind == EMISSION_DIRECTIVE_WEAK_DEFINITION:
                visibility = "weak_definition"
            self.builder.append_symbol_visibility(name, visibility)
        elif kind == EMISSION_DIRECTIVE_METADATA:
            if record.fourth != -1 or record.third < 0 or record.third >= len(self.metadata_lines):
                raise BackendUnavailable("metadata event payload is invalid")
            self.builder.append_chunk(self.metadata_lines[record.third])
        elif kind == EMISSION_DIRECTIVE_SUBSECTIONS and record.third == 0 and record.fourth == -1:
            pass
        else:
            raise BackendUnavailable("typed code directive is unsupported")

    def publish_fragment(self, fragment: CompilerInt2) -> None:
        if self.collecting_optimized:
            if self._defer_module_span:
                self._collect_fragment(fragment)
                return
            self.fragments.start_cursor(fragment)
            record_id = self.fragments.next_record_id()
            while record_id >= 0:
                if record_id >= len(self.fragments.records) // 4:
                    raise BackendUnavailable("emission fragment record ID is invalid")
                record: CompilerInt4 = self.fragments.records.get4_unchecked(record_id)
                if record.second == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
                    self.barrier_depth = advance_aarch64_memory_pair_barrier(self.barrier_depth, record.first == 1)
                record_id = self.fragments.next_record_id()
            self.fragments.extend_fragment(self.module_span, fragment)
            return
        fragments: AArch64EmissionFragments = self.fragments
        records: CompilerIntArena = fragments.records
        flat_ids = None
        words = None
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import (
                flat_publication_ids, flat_publication_words,
            )
            flat_ids = flat_publication_ids(fragments, fragment)
            if flat_ids is not None:
                words = flat_publication_words(records)
        flat_index = 0
        run_index = -1
        run_end = -1
        runs: CompilerIntArena = fragments.spans.runs
        destinations: CompilerIntArena = self.scratch
        cached_symbols = 0
        if records._address != 0 and self._capture_ranges and flat_ids is None:
            bounds: CompilerInt2 = fragments.spans.single_run_bounds(fragment)
            run_index = bounds.first
            run_end = bounds.second
        if run_index >= 0:
            # Only the fresh private driver owns the names for this entire
            # visit. The module span has consumed the selection IDs. Reuse
            # their empty storage without growing it or keeping a raw pointer.
            if (self._shared_direct_capture and self._owns_window_mask
                    and not self._defer_module_span and destinations._length == 0):
                cached_symbols = min(len(fragments.symbol_names), destinations._capacity)
                destinations.append_zeros(cached_symbols)
            record_id = runs.get_unchecked(run_index)
        elif flat_ids is None:
            fragments.start_cursor(fragment)
            record_id = fragments.next_record_id()
        else:
            record_id = flat_ids[0] if flat_ids else -1
        record_count = len(records) // 4
        # Bind the instruction vocabulary once. On pcc1 a tuple of imported
        # constants otherwise does module lookups and allocates on every word.
        empty = EMISSION_RECORD_EMPTY
        directive = EMISSION_RECORD_DIRECTIVE
        barrier = EMISSION_RECORD_MEMORY_PAIR_BARRIER
        label = EMISSION_RECORD_LABEL
        scalar = EMITTED_INSTRUCTION_SCALAR
        move = EMITTED_INSTRUCTION_MOVE
        unscaled = EMITTED_INSTRUCTION_UNSCALED
        call = EMITTED_INSTRUCTION_CALL
        call_fixup = STRUCTURED_FIXUP_CALL
        families = (scalar, move, unscaled, call)
        kinds = (STRUCTURED_FIXUP_BRANCH19, STRUCTURED_FIXUP_BRANCH26,
                 STRUCTURED_FIXUP_BRANCH14, call_fixup, 1, 2, 3, 4, 5)
        pages = (STRUCTURED_RELOCATION_PAGE21, STRUCTURED_RELOCATION_PAGEOFF12,
                 STRUCTURED_RELOCATION_GOT_LOAD_PAGE21, STRUCTURED_RELOCATION_GOT_LOAD_PAGEOFF12)
        while record_id >= 0:
            if record_id >= record_count:
                raise BackendUnavailable("emission fragment record ID is invalid")
            if run_index >= 0:
                # The native span and record ID have both been checked.
                # Read the lanes before any callback may move the arena.
                byte_offset = record_id * 32
                word = load_i64(int_to_ptr(records._address), byte_offset)
                family = load_i64(int_to_ptr(records._address), byte_offset + 8)
                kind = load_i64(int_to_ptr(records._address), byte_offset + 16)
                symbol_id = load_i64(int_to_ptr(records._address), byte_offset + 24)
            elif words is None:
                record: CompilerInt4 = records.get4_unchecked(record_id)
                word = record.first
                family = record.second
                kind = record.third
                symbol_id = record.fourth
            else:
                # The private flat owner is sealed through final publication.
                offset = record_id * 4
                word = words[offset]
                family = words[offset + 1]
                kind = words[offset + 2]
                symbol_id = words[offset + 3]
            if family == empty:
                if word != 0 or kind != 0 or symbol_id != -1:
                    raise BackendUnavailable("empty emission event is invalid")
            elif family == directive:
                if words is None and run_index < 0:
                    self._publish_directive(record)
                else:
                    self._publish_directive(CompilerInt4(word, family, kind, symbol_id))
            elif family == barrier:
                if word not in (0, 1) or kind != 0 or symbol_id != -1:
                    raise BackendUnavailable("emission fragment memory barrier is invalid")
                self.barrier_depth = advance_aarch64_memory_pair_barrier(
                    self.barrier_depth, word == 1,
                )
            elif family == label:
                if kind != 0 or symbol_id != -1:
                    raise BackendUnavailable("emission fragment label metadata is invalid")
                if word < 0 or word >= len(fragments.symbol_names):
                    raise BackendUnavailable("emission fragment label ID is invalid")
                self.builder.append_label(fragments.symbol_names[word])
            else:
                if family not in families:
                    raise BackendUnavailable("emission fragment instruction family is invalid")
                if kind == 0:
                    if symbol_id != -1 or family == call:
                        raise BackendUnavailable("emission fragment relocation is invalid")
                else:
                    if kind not in kinds:
                        raise BackendUnavailable("emission fragment relocation is unsupported")
                    if (family == call) != (kind == call_fixup):
                        raise BackendUnavailable("emission fragment call family is invalid")
                    if family != scalar and family != call:
                        raise BackendUnavailable("emission fragment branch family is invalid")
                    if symbol_id < 0 or symbol_id >= len(fragments.symbol_names):
                        raise BackendUnavailable("emission fragment symbol ID is invalid")
                    if word < 0 or word > 0xFFFFFFFF:
                        raise BackendUnavailable("emission fragment word is outside uint32")
                    if kind < 0:
                        _validate_text_fixup_word(word, kind)
                    # A zero is a miss. A hit proves only the name, never
                    # the record, its fixup kind or the unpatched word.
                    destination = 0
                    if symbol_id < cached_symbols:
                        destination = destinations.get_unchecked(symbol_id)
                    if destination:
                        symbol_id = destination - 1
                    else:
                        symbol = fragments.symbol_names[symbol_id]
                        dotted = kind in pages and symbol.startswith(".")
                        if dotted:
                            # A page reference to a dotted data name cannot
                            # certify that name for a later branch or call.
                            validate_emitted_label_name(symbol[1:])
                        else:
                            validate_emitted_label_name(symbol)
                        destination = intern_emitted_symbol(
                            symbol, self.symbol_ids, self.symbol_names,
                        )
                        if not dotted and symbol_id < cached_symbols:
                            destinations.set_unchecked(symbol_id, destination + 1)
                        symbol_id = destination
                # The builder validates unpatched fixup words and resolves all
                # branch displacements only after the rewritten final layout.
                self.builder.append_encoded(word, kind, symbol_id)
                self.structured_count += 1
                self.direct_count += 1
                if family == move:
                    self.move_count += 1
                elif family == unscaled:
                    self.unscaled_count += 1
                elif family == call:
                    self.call_count += 1
            self.fragment_record_count += 1
            if run_index >= 0:
                run_index += 1
                record_id = runs.get_unchecked(run_index) if run_index < run_end else -1
            elif flat_ids is None:
                record_id = fragments.next_record_id()
            else:
                flat_index += 1
                record_id = flat_ids[flat_index] if flat_index < len(flat_ids) else -1
        if cached_symbols:
            destinations.clear()

    def _collect_fragment(self, fragment: CompilerInt2) -> None:
        fragments = self.fragments
        records = fragments.records
        start = self.scratch._length
        depth = self.barrier_depth
        try:
            fragments.start_cursor(fragment)
            record_id = fragments.next_record_id()
            while record_id >= 0:
                if record_id >= records._length // 4:
                    raise BackendUnavailable("emission fragment record ID is invalid")
                if records.get_unchecked(record_id * 4 + 1) == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
                    self.barrier_depth = advance_aarch64_memory_pair_barrier(
                        self.barrier_depth, records.get_unchecked(record_id * 4) == 1,
                    )
                self.scratch.append(record_id)
                record_id = fragments.next_record_id()
        except Exception:
            self.scratch.truncate(start)
            self.barrier_depth = depth
            raise

    def extend(self, lines: list[str]) -> None:
        if self.collecting_optimized and self._capture_ranges:
            stop = len(lines)
            if stop:
                self._capture_range(lines, 0, stop)
            return
        for raw in lines:
            if "\n" in raw or "\r" in raw:
                for line in raw.splitlines():
                    self.append(line)
            else:
                self.append(raw)

    def release_captured_function(self) -> None:
        require_closed_aarch64_memory_pair_barrier(self.barrier_depth)
        if self._shared_direct_capture:
            if self.direct_index != self.direct_records._length:
                raise BackendUnavailable("direct instruction transport has trailing records")
            self.direct_records.clear()
            self.direct_index = 0
            return
        if self.direct_index * 4 != len(self.direct_records):
            raise BackendUnavailable("direct instruction transport has trailing records")
        self.direct_records.clear()
        self.direct_index = 0
        if self.collecting_optimized:
            if self.direct_semantics is None:
                raise BackendUnavailable("optimized direct semantics owner is missing")
            self.direct_semantics.reset()
        else:
            self.fragments.reset()

    def append(self, line: str) -> None:
        if self.collecting_optimized:
            self._capture_line(line)
            return
        family = self._family_fallback
        if line in (self._direct_placeholder, self._direct_call_placeholder, self._direct_indirect_call_placeholder):
            if self.direct_index * 4 >= len(self.direct_records):
                raise BackendUnavailable("direct instruction transport is truncated")
            record: CompilerInt4 = self.direct_records.get4_unchecked(self.direct_index)
            if line == self._direct_indirect_call_placeholder:
                _require_indirect_call_record(record)
            if (line == self._direct_call_placeholder) != (
                record.second == self._family_call
            ):
                raise BackendUnavailable("direct call marker does not match record family")
            self.direct_index += 1
            self.direct_count += 1
            word = record.first
            family = record.second
            kind = record.third
            symbol_id = record.fourth
            if family == self._family_call:
                word = 0x94000000
                kind = self._fixup_call
            elif kind < 0 and kind not in (
                STRUCTURED_FIXUP_BRANCH26, STRUCTURED_FIXUP_BRANCH19, STRUCTURED_FIXUP_BRANCH14,
            ):
                raise BackendUnavailable("direct instruction relocation kind is invalid")
            if kind != 0:
                if symbol_id < 0 or symbol_id >= len(self.direct_symbols):
                    raise BackendUnavailable("direct instruction relocation symbol is invalid")
                symbol_id = intern_emitted_symbol(
                    self.direct_symbols[symbol_id], self.symbol_ids, self.symbol_names,
                )
            self.builder.append_encoded(word, kind, symbol_id)
        else:
            if line == self._barrier_begin:
                self.barrier_depth = advance_aarch64_memory_pair_barrier(
                    self.barrier_depth, True,
                )
                return
            if line == self._barrier_end:
                self.barrier_depth = advance_aarch64_memory_pair_barrier(
                    self.barrier_depth, False,
                )
                return
            stripped = line.strip()
            current = self.builder.current
            if (
                current is None or not current.is_text or not stripped
                or stripped.startswith(".") or stripped.endswith(":")
            ):
                self.builder.append_chunk(line)
                return
            self.scratch.clear()
            family = append_emitted_instruction_record(
                line, 0, 0, -1, None, self.scratch,
                self.symbol_ids, self.symbol_names,
            )
            if family == self._family_fallback:
                self.fallback_lines.append(line)
                self.builder.append_chunk(line)
                return
            if len(self.scratch) != 4:
                raise BackendUnavailable("emitted instruction must publish one word")
            encoded: CompilerInt4 = self.scratch.get4_unchecked(0)
            self.builder.append_encoded(encoded.second, encoded.third, encoded.fourth)
        self.structured_count += 1
        if family == self._family_unscaled:
            self.unscaled_count += 1
        elif family == self._family_move:
            self.move_count += 1
        elif family == self._family_call:
            self.call_count += 1
        elif family != self._family_scalar:
            raise BackendUnavailable("direct memory instruction family is invalid")


def _require_indirect_call_record(record: CompilerInt4) -> None:
    if (
        record.second != EMITTED_INSTRUCTION_SCALAR or record.third != 0 or record.fourth != -1
        or record.first < 0 or record.first > 0xFFFFFFFF
        or record.first & 0xFFFFFC1F != 0xD63F0000
    ):
        raise BackendUnavailable("direct indirect-call marker does not match a BLR word")


def _function_symbol(name: str) -> str:
    """Resolve one function symbol without a non-self-hostable lambda."""
    return _asm_symbol(name, _MODULE_SYMBOLS)

# SDK mach-o/compact_unwind_encoding.h: standard FP/LR frame, no saved pairs.
_UNWIND_ARM64_MODE_FRAME = 0x04000000

_MEMORY_PAIR_BARRIER_KINDS = (
    "load_atomic",
    "store_atomic",
    "atomicrmw",
    "cmpxchg",
    "fence",
)

_MEMORY_PAIR_BARRIER_KIND_IDS = (
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC,
    PARSED_INSTRUCTION_KIND_ATOMICRMW,
    PARSED_INSTRUCTION_KIND_CMPXCHG,
    PARSED_INSTRUCTION_KIND_FENCE,
)

_INDEXED_FIXED_PAYLOAD_KIND_IDS = (
    PARSED_INSTRUCTION_KIND_CALL,
    PARSED_INSTRUCTION_KIND_ALLOCA,
    PARSED_INSTRUCTION_KIND_LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_STORE,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC,
    PARSED_INSTRUCTION_KIND_CAST,
    PARSED_INSTRUCTION_KIND_ICMP,
    PARSED_INSTRUCTION_KIND_BINOP,
    PARSED_INSTRUCTION_KIND_SELECT,
    PARSED_INSTRUCTION_KIND_GEP,
)


def _append_compact_unwind(
    lines: list[str],
    functions: list[ParsedFunction],
    module_symbols: PreparedModuleSymbols,
    target_offsets: dict[str, int] | None = None,
    target_text_size: int = 0,
) -> list[str]:
    """Append one exact frame-mode compact-unwind row per function.

    Every function emitted by this backend immediately saves FP/LR and makes
    x29 the frame pointer.  Function sizes are measured from the final text,
    after the peephole passes, so removed instructions cannot leave stale
    unwind ranges.
    """
    if not functions:
        return lines

    symbols = [_asm_symbol(func.name, module_symbols) for func in functions]
    if target_offsets is None:
        offsets, text_offset = measure_text_layout(lines)
    else:
        offsets = target_offsets
        text_offset = target_text_size

    missing = [symbol for symbol in symbols if symbol not in offsets]
    if missing:
        raise BackendUnavailable(
            "self backend could not locate function labels for compact "
            f"unwind: {missing!r}"
        )

    starts = sorted((offsets[symbol], symbol) for symbol in symbols)
    result = list(lines)
    result.append(".section __LD,__compact_unwind,regular,debug")
    result.append(".p2align 3")
    for index, (start, symbol) in enumerate(starts):
        end = starts[index + 1][0] if index + 1 < len(starts) else text_offset
        length = end - start
        if length <= 0 or length % 4 != 0 or length > 0xFFFFFFFF:
            raise BackendUnavailable(
                f"bad compact-unwind range for {symbol!r}: {start}..{end}"
            )
        result.append(f"  .quad {symbol}")
        result.append(f"  .long {length}")
        result.append(f"  .long {_UNWIND_ARM64_MODE_FRAME}")
        result.append("  .quad 0")
        result.append("  .quad 0")
    return result


def _emit_trace(message: str) -> None:
    """Coarse phase marker for diagnosing self-compiled backend failures.

    pcc1 raises runtime-generated exceptions with no message, so a failing
    stage inside the emitter is otherwise invisible: the only surface is
    `PCC-PY-COMPILE-001 ... exception_type=Exception`.  Gated on
    PCC_DEBUG_SELF_BACKEND_TRACE so it costs one env probe otherwise.
    """
    if os.environ.get("PCC_DEBUG_SELF_BACKEND_TRACE"):
        sys.stderr.write("[self.emit] " + message + "\n")


def emit_aarch64_darwin_asm(ir_text: str, optimize: bool = True) -> str:
    # ``ir_text`` is a borrowed function parameter.  The self-compiled path
    # forwards it through the prepare/parser stack.  Keep this wrapper short:
    # the prepared module crosses the next call as an owned return value, while
    # the large source string no longer shares a frame with every emit pass.
    owned_ir_text = ir_text + ""
    _emit_trace("prepare begin bytes=" + str(len(owned_ir_text)))
    timing_arm_scope = 0
    if _worker_phase_observer.active:
        timing_arm_scope = _worker_phase_observer.arm_text()
    prepared = prepare_module_for_target(
        owned_ir_text,
        aggregate_returned_indirect=_aggregate_returned_indirect,
        aggregate_returned_indirect_indexed=(
            _aggregate_returned_indirect_indexed
        ),
        materialize_legacy_slots=False,
        source_debug=True,
    )
    if timing_arm_scope:
        _worker_phase_observer.prepared(timing_arm_scope)
    _emit_trace("prepare end")
    if timing_arm_scope:
        _worker_phase_observer.begin_module_emit(timing_arm_scope)
    return _emit_prepared_aarch64_darwin_module(
        prepared,
        optimize,
        profile_ir_text=owned_ir_text,
    )


def emit_aarch64_darwin_indexed_module(
    module, optimize: bool = True, *, phase_timing=None,
) -> str:
    """Emit an already-indexed module through the ordinary verified backend."""
    prepared = prepare_parsed_module_for_target(
        module,
        aggregate_returned_indirect=_aggregate_returned_indirect,
        aggregate_returned_indirect_indexed=(
            _aggregate_returned_indirect_indexed
        ),
        materialize_legacy_slots=False,
        source_debug=True,
        phase_timing=phase_timing,
    )
    return _emit_prepared_aarch64_darwin_module(
        prepared,
        optimize,
        profile_ir_text="",
        phase_timing=phase_timing,
    )


def emit_aarch64_darwin_indexed_lines(
    module,
    optimize: bool = True,
    *,
    phase_timing=None,
) -> list[str]:
    """Emit the indexed module without materializing a joined text string."""

    prepared = prepare_parsed_module_for_target(
        module,
        aggregate_returned_indirect=_aggregate_returned_indirect,
        aggregate_returned_indirect_indexed=(
            _aggregate_returned_indirect_indexed
        ),
        materialize_legacy_slots=False,
        source_debug=True,
        phase_timing=phase_timing,
    )
    return _emit_prepared_aarch64_darwin_lines(
        prepared,
        optimize,
        profile_ir_text="",
        phase_timing=phase_timing,
    )


def emit_aarch64_darwin_indexed_transport(
    module,
    optimize: bool = True,
    structured_instructions: bool = True,
    *,
    profile_ir_text: str = "",
    phase_timing=None,
    _canonical_differential: bool = False,
) -> StructuredAArch64Module:
    """Emit indexed code plus final structured section payloads.

    ``profile_ir_text`` is the module's IR text when it was parsed from text;
    the code-profile function order reads it exactly as the text route does.

    The private test-only canonical differential switch withholds the
    fresh owner capability, never disables optimization or semantic checks.
    The ordinary default remains the real production dispatch.
    """

    if _canonical_differential and (not optimize or not structured_instructions):
        raise BackendUnavailable("canonical differential requires optimized indexed object emission")
    prepared = prepare_parsed_module_for_target(
        module,
        aggregate_returned_indirect=_aggregate_returned_indirect,
        aggregate_returned_indirect_indexed=(
            _aggregate_returned_indirect_indexed
        ),
        materialize_legacy_slots=False,
        source_debug=True,
        phase_timing=phase_timing,
    )
    if has_source_debug(prepared.functions):
        if _canonical_differential:
            for func in prepared.functions:
                get_indexed_function_kernel(func).close_native_tables()
            raise BackendUnavailable("canonical differential requires optimized indexed object emission")
        optimize = False
    structured_sections = []
    native_text = structured_instructions
    encoded_line_records = None if native_text else CompilerIntArena()
    structured_symbol_names: list[str] = []
    structured_counts: list[int] = []
    native_undefined: list[str] = []
    native_fallback_lines: list[str] = []
    lines = _emit_prepared_aarch64_darwin_lines(
        prepared,
        optimize,
        profile_ir_text=profile_ir_text,
        structured_sections=structured_sections,
        encoded_line_records=(
            encoded_line_records if structured_instructions else None
        ),
        structured_symbol_names=(
            structured_symbol_names if structured_instructions else None
        ),
        structured_counts=(
            structured_counts if structured_instructions else None
        ),
        native_undefined=native_undefined if native_text else None,
        native_fallback_lines=native_fallback_lines if native_text else None,
        phase_timing=phase_timing,
        _canonical_differential=_canonical_differential,
    )
    if not structured_instructions:
        structured_counts = [0, 0, 0, 0, 0, 0, 0]
    elif len(structured_counts) != 7:
        raise BackendUnavailable("structured instruction inventory is missing")
    return StructuredAArch64Module(
        lines,
        tuple(structured_sections),
        encoded_line_records,
        tuple(structured_symbol_names),
        structured_counts[0],
        structured_counts[1],
        structured_counts[2],
        structured_counts[3],
        structured_counts[4],
        structured_counts[5],
        native_text,
        tuple(native_undefined),
        tuple(native_fallback_lines),
        structured_counts[6],
    )


_AARCH64_EMISSION_ACTIVE = False


def retire_aarch64_module_state() -> None:
    """Drop prior-module roots after all object and unwind consumers finish."""
    global _MODULE_SYMBOLS
    if _AARCH64_EMISSION_ACTIVE:
        raise BackendUnavailable("cannot retire active AArch64 emission")
    require_direct_instruction_capture_idle()
    _MODULE_SYMBOLS = PreparedModuleSymbols(
        internal_prefix="", defined_symbols=frozenset(),
        internal_symbols=frozenset(), thread_local_symbols=frozenset(),
    )


def _stack_map_plan(func, globals_, tables: bool) -> FunctionStackMapPlan:
    identity = _function_symbol(func.name)
    if tables:
        return build_function_stack_map_plan(
            func, globals_, target="aarch64-darwin", identity_name=identity,
        )
    return unpublished_stack_map_plan(
        func, target="aarch64-darwin", identity_name=identity,
    )


def _emit_prepared_aarch64_darwin_lines(
    prepared: PreparedSelfBackendModule,
    optimize: bool = True,
    *,
    profile_ir_text: str = "",
    close_native_tables: bool = True,
    structured_sections=None,
    encoded_line_records: CompilerIntArena | None = None,
    structured_symbol_names: list[str] | None = None,
    structured_counts: list[int] | None = None,
    native_undefined: list[str] | None = None,
    native_fallback_lines: list[str] | None = None,
    phase_timing=None,
    _canonical_differential: bool = False,
) -> list[str]:
    global _AARCH64_EMISSION_ACTIVE
    # A malformed module reaches the nesting and target checks below, which
    # report it, instead of failing here on the missing attribute.
    if has_source_debug(getattr(prepared, "functions", ())):
        optimize = False
    direct_instruction_capture = (
        encoded_line_records is not None and not optimize
    ) or native_undefined is not None
    # A nested entry must fail before it can close or contaminate its caller's
    # arena. The ordinary ASM path must not inherit a structured caller either.
    if _AARCH64_EMISSION_ACTIVE:
        raise BackendUnavailable("AArch64 emission is already active")
    _AARCH64_EMISSION_ACTIVE = True
    native_sink: _NativeAArch64Emission | None = None
    try:
        if direct_instruction_capture:
            begin_direct_instruction_capture(capture_semantics=optimize)
        else:
            require_direct_instruction_capture_idle()
        try:
            if native_undefined is not None:
                from .self_backend_aarch64_typed_peepholes import _owned_timer_is_canonical
                native_sink = _NativeAArch64Emission(optimize=optimize, owned_stack_windows=_owned_timer_is_canonical(phase_timing))
                # Only this factory owns the complete private live event stream.
                # Public sinks and arbitrary timer observers retain every pass.
                if optimize:
                    from .indexed_phase_timing import worker_owned_finalize_timing_is_stable
                    native_sink._owns_window_mask = (
                        phase_timing is None or worker_owned_finalize_timing_is_stable(phase_timing)
                    )
                # Only this factory owns the entire fresh capture lifecycle.
                # Public sink construction and native scalar storage never grant
                # permission to consume the old span-owner after mode1.
                if (optimize and native_sink._owned_stack_windows
                        and not _canonical_differential
                        and native_sink.fragments.spans.nodes._address == 0
                        and native_sink.fragments.spans.spans._address == 0):
                    native_sink._span_owner_transfer = _SpanOwnerTransfer(native_sink.fragments.spans)
                    if sys.implementation.name == "cpython":
                        native_sink._span_owner_transfer.flat_sequence = native_sink._owns_window_mask
                        if native_sink._span_owner_transfer.flat_sequence:
                            from .self_backend_aarch64_host_flat_sequence import initialize_private_packed_lanes, begin_private_module_ids
                            if initialize_private_packed_lanes(native_sink.fragments):
                                begin_private_module_ids(native_sink)
                    native_sink._peephole_boundary_retirement = _PeepholeBoundaryRetirement(native_sink.fragments)
                if (optimize and native_sink._owns_window_mask and not _canonical_differential
                        and native_sink.fragments.semantics is not None
                        and not native_sink.fragments.semantics.verify_each):
                    # Same capture/commit algorithm on native and host. Only
                    # host's monkeypatch-capable callback route can revoke the
                    # private producer authority before binding.
                    capture_owner_safe = True
                    if sys.implementation.name == "cpython":
                        from .self_backend_aarch64_host_flat_sequence import flat_methods_stable
                        capture_owner_safe = flat_methods_stable()
                    if capture_owner_safe:
                        native_sink._bind_shared_direct_capture()
                        if sys.implementation.name == "cpython":
                            native_sink._capture_ranges = getattr(
                                native_sink.fragments, "_private_module_ids", None,
                            ) is not None
                        else:
                            # The textual encoder uses scratch only on the
                            # unoptimized route. Here it owns live IDs until
                            # the complete module is handed to the first pass.
                            native_sink._defer_module_span = True
                            native_sink._capture_ranges = True
            return _emit_prepared_aarch64_darwin_lines_active(
                prepared,
                optimize,
                profile_ir_text=profile_ir_text,
                close_native_tables=close_native_tables,
                structured_sections=structured_sections,
                encoded_line_records=encoded_line_records,
                structured_symbol_names=structured_symbol_names,
                structured_counts=structured_counts,
                native_sink=native_sink,
                native_undefined=native_undefined,
                native_fallback_lines=native_fallback_lines,
                phase_timing=phase_timing,
            )
        finally:
            if native_sink is not None:
                native_sink.close()
            if direct_instruction_capture:
                end_direct_instruction_capture()
    finally:
        _AARCH64_EMISSION_ACTIVE = False


def _emit_prepared_aarch64_darwin_lines_active(
    prepared: PreparedSelfBackendModule,
    optimize: bool = True,
    *,
    profile_ir_text: str = "",
    close_native_tables: bool = True,
    structured_sections=None,
    encoded_line_records: CompilerIntArena | None = None,
    structured_symbol_names: list[str] | None = None,
    structured_counts: list[int] | None = None,
    native_sink: _NativeAArch64Emission | None = None,
    native_undefined: list[str] | None = None,
    native_fallback_lines: list[str] | None = None,
    phase_timing=None,
) -> list[str]:
    global _MODULE_SYMBOLS
    direct_instruction_capture = encoded_line_records is not None and not optimize
    triple = prepared.triple
    if triple != "unknown-unknown-unknown" and not (is_aarch64_darwin_triple(triple) or is_aarch64_linux_triple(triple)):
        raise BackendUnavailable(
            f"self backend asm MVP only supports AArch64 Darwin, got {triple!r}"
        )
    if (
        str(os.environ.get("PCC_SELF_TARGET_PASS_TRANSPORT", "") or "").strip().lower()
        == "memory" and not has_source_debug(prepared.functions)
    ):
        prepared = run_self_target_memory_pass_pipeline(
            prepared,
            "self-aarch64-darwin-v0",
            raw_passes=None,
            raw_transport="memory",
        )

    globals_ = prepared.globals_
    _emit_trace("order profile begin")
    functions, _profile_decision = apply_function_order_profile(
        prepared.functions,
        ir_text=profile_ir_text,
        target=triple,
    )
    _MODULE_SYMBOLS = prepared.module_symbols
    # Reused parsed modules must start from complete ordinary-call plans;
    # eligibility is proved again for this target/optimization invocation.
    for func in functions:
        func.aarch64_tail_call_ids = []
    emit_stack_map_tables = False
    if functions:
        emit_stack_map_tables = precise_stackmap_tables_enabled(triple)
    _emit_trace("stack map plans begin funcs=" + str(len(functions)))
    if phase_timing is not None:
        phase_start = phase_timing.start()
    reuse_frame_plan = False
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_methods_stable
        if (type(native_sink) is _NativeAArch64Emission and native_sink._owns_window_mask
                and native_sink._span_owner_transfer is not None
                and native_sink.fragments.semantics is not None
                and not native_sink.fragments.semantics.verify_each):
            transfer = native_sink._span_owner_transfer
            reuse_frame_plan = transfer.valid and transfer.flat_sequence and flat_methods_stable()
    if emit_stack_map_tables:
        stack_map_plans = {
            plan.function_name: plan
            for plan in build_stack_map_plans(
                functions,
                globals_,
                target="aarch64-darwin",
                function_symbol=_function_symbol,
                _share_globals_index=True,
            )
        }
    else:
        stack_map_plans = {
            func.name: _stack_map_plan(func, globals_, False) for func in functions
        }
    if phase_timing is not None:
        phase_timing.add(5, phase_start)

    _emit_trace("stack map plans end")
    lines = _emit_globals(globals_, _MODULE_SYMBOLS)
    if native_sink is not None:
        native_sink.extend_metadata(lines)
        lines = []
    _emit_trace("globals end")
    debug_plans: list[DebugFunctionPlan] = []
    cold_fallthrough_edges: list[tuple[str, str, str]] = []
    if functions:
        if native_sink is None:
            lines.append(".section __TEXT,__text,regular,pure_instructions")
        else:
            if native_sink.collecting_optimized:
                native_sink.append_code_directive(EMISSION_DIRECTIVE_TEXT_SECTION)
            else:
                native_sink.append(".section __TEXT,__text,regular,pure_instructions")
        for func in functions:
            # Plan before the prologue invokes block-local allocation.  The
            # allocator extends the delayed multiply operands through the
            # consumer and discards any plan whose stack fallback was reused.
            _emit_trace("func begin " + str(func.name))
            plan_aarch64_tail_calls(func, stack_map_plans[func.name], enabled=optimize)
            require_planned_tail_calls(func)
            if func.aarch64_tail_call_ids:
                previous_plan = stack_map_plans[func.name]
                if phase_timing is not None:
                    phase_start = phase_timing.start()
                stack_map_plans[func.name] = _stack_map_plan(
                    func, globals_, emit_stack_map_tables,
                )
                if phase_timing is not None:
                    phase_timing.add(5, phase_start)
                if previous_plan.packed_records is not None:
                    previous_plan.packed_records.close()
            plan_aarch64_madd_fusions(func, enabled=optimize)
            plan_aarch64_canonical_error_fallthroughs(
                func,
                enabled=optimize,
            )
            for source_block, error_block, success_block in (
                func.aarch64_cold_fallthrough_edges
            ):
                cold_fallthrough_edges.append(
                    (
                        _block_label(func.name, source_block),
                        _block_label(func.name, error_block),
                        _block_label(func.name, success_block),
                    )
                )
            note_aarch64_reload_destinations(func, stack_map_plans[func.name])
            allocate_aarch64_block_registers(func)
            if sys.implementation.name == "cpython":
                capture_remaps = reuse_frame_plan and flat_methods_stable()
            else:
                # Only a private, single-use indexed emission owns the plan.
                capture_remaps = native_sink is not None and close_native_tables
            if capture_remaps:
                frame_layout = compact_aarch64_frame(
                    func, stack_map_plans[func.name], _capture_remaps=True,
                )
            else:
                frame_layout = compact_aarch64_frame(func, stack_map_plans[func.name])
            try:
                if frame_layout.moved:
                    previous_plan = stack_map_plans[func.name]
                    remapped = None
                    if sys.implementation.name == "cpython":
                        capture_remaps = capture_remaps and flat_methods_stable()
                    if capture_remaps:
                        remapped = try_remap_owned_stack_map_plan(func, previous_plan, frame_layout)
                    if remapped is None:
                        stack_map_plans[func.name] = _stack_map_plan(
                            func, globals_, emit_stack_map_tables,
                        )
                        if previous_plan.packed_records is not None:
                            previous_plan.packed_records.close()
                    else:
                        stack_map_plans[func.name] = remapped
                note_aarch64_reload_destinations(func, stack_map_plans[func.name])
                if phase_timing is not None:
                    phase_start = phase_timing.start()
                debug_plan = None
                source_info = function_debug(func)
                if source_info is not None:
                    debug_plan = DebugFunctionPlan(
                        func.type_context.debug_info, source_info,
                        _function_symbol(func.name), stack_map_plans[func.name].end_label,
                    )
                    debug_plans.append(debug_plan)
                if optimize and "__pcc_owned_gc_short_paths_v1" in _MODULE_SYMBOLS.internal_symbols:
                    func.aarch64_gc_guards = {}
                if native_sink is None:
                    lines.extend(_emit_function(
                        func, stack_map_plans[func.name], debug_plan=debug_plan, phase_timing=phase_timing,
                        frame_padding=frame_layout.padding,
                    ))
                else:
                    _emit_function(
                        func, stack_map_plans[func.name], native_sink=native_sink,
                        debug_plan=debug_plan, phase_timing=phase_timing,
                        frame_padding=frame_layout.padding,
                    )
                    native_sink.release_captured_function()
            finally:
                func.aarch64_gc_guards = None
                frame_layout.restore(func)
            if native_sink is not None and close_native_tables:
                # Final machine words and stackmap records own their offsets.
                get_indexed_function_kernel(func).close_native_tables()
            if phase_timing is not None:
                phase_timing.add(6, phase_start)
    if phase_timing is not None:
        phase_start = phase_timing.start()
        if native_sink is not None:
            finalize_phase_start = phase_timing.begin_backend_finalize("prepare")
            prepare_progress = begin_aarch64_prepare_progress(phase_timing, "retire_emission")
    # All function bodies and native captures have finished. Retire only the
    # private plans' emission storage before final layout/metadata allocate.
    # Keep the eager planning and callback order: callbacks or repeated names
    # can make a later body reuse an earlier dictionary entry. Record/root
    # metadata and exceptional labels remain live for the final consumers.
    for plan in stack_map_plans.values():
        if plan.packed_records is not None:
            plan.packed_records.retire_emission_state()
    if native_sink is not None:
        if phase_timing is not None:
            complete_aarch64_prepare_progress(phase_timing, "retire_emission", prepare_progress)
        if (
            structured_sections is None or structured_counts is None
            or native_undefined is None or native_fallback_lines is None
        ):
            raise BackendUnavailable("native text emission sinks are incomplete")
        if optimize:
            if phase_timing is not None:
                prepare_progress = begin_aarch64_prepare_progress(phase_timing, "metadata_labels")
            metadata_labels: set[str] = set()
            for func in functions:
                plan = stack_map_plans[func.name]
                packed = plan.packed_records
                if packed is not None:
                    exceptional_blocks = packed.exceptional_blocks
                else:
                    exceptional_blocks = [record.exceptional_block for record in plan.records]
                for exceptional_block in exceptional_blocks:
                    if exceptional_block:
                        metadata_labels.add(_block_label(func.name, exceptional_block))
            if phase_timing is not None:
                complete_aarch64_prepare_progress(phase_timing, "metadata_labels", prepare_progress)
            native_sink.finish_optimized_instructions(
                metadata_labels, cold_fallthrough_edges, phase_timing=phase_timing,
            )
        if phase_timing is not None:
            phase_timing.complete_backend_finalize("prepare", finalize_phase_start)
            finalize_phase_start = phase_timing.begin_backend_finalize("layout")
        native_sink.builder.finalize_text_layout()
        target_offsets = native_sink.builder.text_label_offsets()
        if phase_timing is not None:
            phase_timing.complete_backend_finalize("layout", finalize_phase_start)
            finalize_phase_start = phase_timing.begin_backend_finalize("stackmaps")
        if functions:
            if emit_stack_map_tables:
                ordered_native_plans = tuple(stack_map_plans[func.name] for func in functions)
                structured_sections.append(build_aarch64_stack_map_section(
                    [], ordered_native_plans,
                    function_symbol=_function_symbol, block_label=_block_label,
                    target_offsets=target_offsets,
                ))
            else:
                for func in functions:
                    packed_records = stack_map_plans[func.name].packed_records
                    if packed_records is not None:
                        packed_records.close()
            if close_native_tables:
                for func in functions:
                    get_indexed_function_kernel(func).close_native_tables()
        if phase_timing is not None:
            phase_timing.complete_backend_finalize("stackmaps", finalize_phase_start)
        if not is_aarch64_linux_triple(triple):
            if phase_timing is not None:
                finalize_phase_start = phase_timing.begin_backend_finalize("unwind")
            native_sink.extend(_append_compact_unwind(
                [], functions, _MODULE_SYMBOLS, target_offsets,
                native_sink.builder.text_size(),
            ))
            if phase_timing is not None:
                phase_timing.complete_backend_finalize("unwind", finalize_phase_start)
        if phase_timing is not None:
            finalize_phase_start = phase_timing.begin_backend_finalize("dwarf")
        structured_sections.extend(build_dwarf_sections(debug_plans, target_offsets))
        if phase_timing is not None:
            phase_timing.complete_backend_finalize("dwarf", finalize_phase_start)
            finalize_phase_start = phase_timing.begin_backend_finalize("sections")
        native_sink.append(".subsections_via_symbols")
        sections, undefined = native_sink.builder.finish(structured_sections)
        structured_sections.clear()
        structured_sections.extend(sections)
        native_undefined.extend(undefined)
        native_fallback_lines.extend(native_sink.fallback_lines)
        structured_counts.extend([
            native_sink.structured_count, len(native_sink.fallback_lines),
            native_sink.unscaled_count, native_sink.move_count,
            native_sink.call_count, native_sink.direct_count,
            native_sink.fragment_record_count,
        ])
        if phase_timing is not None:
            phase_timing.complete_backend_finalize("sections", finalize_phase_start)
            phase_timing.add(7, phase_start)
        return []
    if optimize:
        lines = _forward_adjacent_stack_store_load(lines)
        lines = _forward_one_intervening_stack_store_load(lines)
        lines = _fold_zero_store_source(lines)
        lines = _fold_mov_store_source(lines)
        lines = _fold_zero_compare_immediate(lines)
        lines = _fold_mov_compare_source(lines)
        lines = _fold_mov_zero_branch_source(lines)
        lines = _fold_mov_arith_self_update(lines)
        lines = _fold_scratch_def_into_move(lines)
        lines = _fold_mov_mov_chain(lines)
        lines = _fold_zero_test_branch(lines)
        lines = _fold_forwarded_cset_branch(lines)
        lines = _fold_cset_zero_branch(lines)
        lines = _drop_dead_cset_branch_stores(lines)
        lines = _fold_sign_extending_load(lines)
        metadata_labels: set[str] = set()
        for func in functions:
            plan = stack_map_plans[func.name]
            packed = plan.packed_records
            if packed is not None:
                exceptional_blocks = packed.exceptional_blocks
            else:
                exceptional_blocks = [record.exceptional_block for record in plan.records]
            for exceptional_block in exceptional_blocks:
                if exceptional_block:
                    metadata_labels.add(_block_label(func.name, exceptional_block))
        lines = _thread_trampoline_branches(lines, metadata_labels)
        # This fresh proof list is owned by this ordinary emission. The
        # public/direct helper and custom timers keep their ordered search.
        from .indexed_phase_timing import worker_owned_finalize_timing_is_stable
        if (_fold_cond_branch_to_fallthrough is _ORIGINAL_LEGACY_COND_FALLTHROUGH
                and (phase_timing is None or worker_owned_finalize_timing_is_stable(phase_timing))):
            lines = _fold_cond_branch_to_fallthrough_owned(
                lines, cold_fallthrough_edges,
            )
        else:
            lines = _fold_cond_branch_to_fallthrough(
                lines,
                cold_fallthrough_edges,
            )
        lines = _drop_fallthrough_uncond_branches(lines)
        lines = _drop_unreferenced_empty_local_labels(lines, metadata_labels)
        # Last: liveness needs the final branches and labels of each function.
        lines = elide_dead_tlv_resolver_saves(lines)
    # Run after register allocation and every instruction-deleting peephole,
    # but before compact-unwind sizing.  Even with optimization disabled this
    # finalizer removes the source-semantics barrier pseudo-directives.
    lines = pair_adjacent_aarch64_64bit_memory_ops(lines, enabled=optimize)
    if optimize:
        # Last: needs the final instruction before each loop record label.
        lines = _drop_loop_separator_nops(lines)
    direct_instruction_records = None
    direct_instruction_symbols = None
    if direct_instruction_capture:
        direct_instruction_records = borrow_direct_instruction_records()
        direct_instruction_symbols = borrow_direct_instruction_symbol_names()
    if encoded_line_records is not None:
        if structured_symbol_names is None:
            raise BackendUnavailable("structured symbol-name sink is missing")
        structured_symbol_ids: dict[str, int] = {}
        structured_instruction_count = 0
        fallback_instruction_count = 0
        structured_unscaled_count = 0
        structured_move_count = 0
        structured_call_count = 0
        direct_instruction_index = 0
        in_text = False
        line_index = 0
        while line_index < len(lines):
            line = lines[line_index]
            if (
                direct_instruction_records is not None
                and line in (
                    DIRECT_INSTRUCTION_PLACEHOLDER, DIRECT_CALL_INSTRUCTION_PLACEHOLDER,
                    DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER,
                )
            ):
                if direct_instruction_index * 4 >= len(direct_instruction_records):
                    raise BackendUnavailable(
                        "direct instruction transport is truncated"
                    )
                direct_record = direct_instruction_records.get4_unchecked(
                    direct_instruction_index
                )
                if line == DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER:
                    _require_indirect_call_record(direct_record)
                if (line == DIRECT_CALL_INSTRUCTION_PLACEHOLDER) != (
                    direct_record.second == EMITTED_INSTRUCTION_CALL
                ):
                    raise BackendUnavailable("direct call marker does not match record family")
                direct_instruction_index += 1
                word = direct_record.first
                relocation_kind = direct_record.third
                final_symbol_id = direct_record.fourth
                if direct_record.second == EMITTED_INSTRUCTION_CALL:
                    word = 0x94000000
                    relocation_kind = STRUCTURED_FIXUP_CALL
                    structured_call_count += 1
                elif relocation_kind < 0 and relocation_kind not in (
                    STRUCTURED_FIXUP_BRANCH26, STRUCTURED_FIXUP_BRANCH19, STRUCTURED_FIXUP_BRANCH14,
                ):
                    raise BackendUnavailable(
                        "direct instruction relocation kind is invalid"
                    )
                if relocation_kind != 0:
                    if (
                        direct_instruction_symbols is None
                        or final_symbol_id < 0
                        or final_symbol_id >= len(direct_instruction_symbols)
                    ):
                        raise BackendUnavailable(
                            "direct instruction relocation symbol is invalid"
                        )
                    final_symbol_id = intern_emitted_symbol(
                        direct_instruction_symbols[final_symbol_id],
                        structured_symbol_ids,
                        structured_symbol_names,
                    )
                encoded_line_records.append4(
                    line_index, word, relocation_kind, final_symbol_id,
                )
                if direct_record.second == EMITTED_INSTRUCTION_UNSCALED:
                    structured_unscaled_count += 1
                elif direct_record.second == EMITTED_INSTRUCTION_MOVE:
                    structured_move_count += 1
                elif direct_record.second not in (
                    EMITTED_INSTRUCTION_CALL,
                    EMITTED_INSTRUCTION_SCALAR,
                ):
                    raise BackendUnavailable(
                        "direct memory instruction family is invalid"
                    )
                lines[line_index] = ""
                structured_instruction_count += 1
                line_index += 1
                continue
            stripped = line.strip()
            if stripped.startswith(".section "):
                in_text = stripped[len(".section "):].startswith(
                    "__TEXT,__text,"
                )
                line_index += 1
                continue
            if not in_text or not stripped:
                line_index += 1
                continue
            if stripped.endswith(":"):
                line_index += 1
                continue
            if stripped.startswith("."):
                line_index += 1
                continue

            instruction_family = append_emitted_instruction_record(
                line,
                line_index,
                0,
                -1,
                None,
                encoded_line_records,
                structured_symbol_ids,
                structured_symbol_names,
            )
            if instruction_family == EMITTED_INSTRUCTION_UNSCALED:
                structured_unscaled_count += 1
            elif instruction_family == EMITTED_INSTRUCTION_MOVE:
                structured_move_count += 1
            elif instruction_family == EMITTED_INSTRUCTION_CALL:
                structured_call_count += 1
            if instruction_family != EMITTED_INSTRUCTION_FALLBACK:
                lines[line_index] = ""
                structured_instruction_count += 1
            else:
                fallback_instruction_count += 1
            line_index += 1
        if (
            direct_instruction_records is not None
            and direct_instruction_index * 4 != len(direct_instruction_records)
        ):
            raise BackendUnavailable(
                "direct instruction transport has trailing records"
            )
        if structured_counts is None:
            raise BackendUnavailable(
                "structured instruction count sink is missing"
            )
        structured_counts.append(structured_instruction_count)
        structured_counts.append(fallback_instruction_count)
        structured_counts.append(structured_unscaled_count)
        structured_counts.append(structured_move_count)
        structured_counts.append(structured_call_count)
        structured_counts.append(direct_instruction_index)
        structured_counts.append(0)
    # All code-changing passes and the structured-record adapter have finished.
    # Measure the same relaxed layout that the section assembler will consume;
    # no instruction or label may be added after offset metadata is serialized.
    target_offsets: dict[str, int] = {}
    target_text_size = 0
    if functions:
        target_offsets, target_text_size = _measure_owned_text_layout(
            lines, encoded_line_records,
            () if structured_symbol_names is None else structured_symbol_names,
        )
        if emit_stack_map_tables:
            ordered_stack_map_plans = tuple(
                stack_map_plans[func.name] for func in functions
            )
            if structured_sections is None:
                lines.extend(render_aarch64_stack_map_section(
                    lines,
                    ordered_stack_map_plans,
                    function_symbol=_function_symbol,
                    block_label=_block_label,
                    target_offsets=target_offsets,
                ))
            else:
                structured_sections.append(build_aarch64_stack_map_section(
                    lines,
                    ordered_stack_map_plans,
                    function_symbol=_function_symbol,
                    block_label=_block_label,
                    target_offsets=target_offsets,
                ))
        else:
            for func in functions:
                packed_records = stack_map_plans[func.name].packed_records
                if packed_records is not None:
                    packed_records.close()
        if close_native_tables:
            for func in functions:
                get_indexed_function_kernel(func).close_native_tables()
    if not is_aarch64_linux_triple(triple):
        lines = _append_compact_unwind(
            lines, functions, _MODULE_SYMBOLS, target_offsets, target_text_size,
        )
    debug_sections = build_dwarf_sections(debug_plans, target_offsets)
    if structured_sections is None:
        lines.extend(render_dwarf_sections(debug_sections))
    else:
        structured_sections.extend(debug_sections)
    if lines:
        lines.append(".subsections_via_symbols")
    if phase_timing is not None:
        phase_timing.add(7, phase_start)
    return lines


def _emit_prepared_aarch64_darwin_module(
    prepared: PreparedSelfBackendModule,
    optimize: bool = True,
    *,
    profile_ir_text: str = "",
    close_native_tables: bool = True,
    phase_timing=None,
) -> str:
    lines = _emit_prepared_aarch64_darwin_lines(
        prepared,
        optimize,
        profile_ir_text=profile_ir_text,
        close_native_tables=close_native_tables,
        phase_timing=phase_timing,
    )
    if phase_timing is not None:
        phase_start = phase_timing.start()
    result = "\n".join(lines) + "\n"
    if phase_timing is not None:
        phase_timing.add(7, phase_start)
    return result


def _parse_stack_transfer(line: str, opcode: str) -> tuple[str, str] | None:
    prefix = f"  {opcode} "
    if not line.startswith(prefix):
        return None
    rest = line[len(prefix) :]
    try:
        reg, addr = rest.split(", ", 1)
    except ValueError:
        return None
    if not addr.startswith("[x29, #-") or not addr.endswith("]"):
        return None
    return reg, addr[len("[x29, #-") : -1]


def _forward_move(dest_reg: str, src_reg: str) -> str | None:
    # No MOV encoding transfers directly between WSP and WZR.
    if (dest_reg == "wsp" and src_reg == "wzr") or (dest_reg == "wzr" and src_reg == "wsp"):
        return None
    # W writes zero-extend into X even when the low 32 bits are unchanged.
    if dest_reg == src_reg and not dest_reg.startswith("w"):
        return ""
    if len(dest_reg) < 2 or len(src_reg) < 2 or dest_reg[0] != src_reg[0]:
        return None
    if dest_reg[0] in ("d", "s"):
        return f"  fmov {dest_reg}, {src_reg}"
    if dest_reg[0] in ("x", "w"):
        return f"  mov {dest_reg}, {src_reg}"
    return None


def _register_alias_key(reg: str) -> str:
    if len(reg) < 2:
        return reg
    prefix = reg[0]
    index = reg[1:]
    if prefix in ("w", "x"):
        return "gpr:" + index
    if prefix in ("s", "d"):
        return "fp:" + index
    return reg


def _forward_stack_load_move(
    load_opcode: str, dest_reg: str, src_reg: str
) -> str | None:
    if load_opcode == "ldurb":
        if not dest_reg.startswith("w") or not src_reg.startswith("w"):
            return None
        return f"  and {dest_reg}, {src_reg}, #0xff"
    return _forward_move(dest_reg, src_reg)


def _forward_adjacent_stack_store_load(lines: list[str]) -> list[str]:
    out: list[str] = []
    pairs = (("stur", "ldur"), ("sturb", "ldurb"))
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            for store_opcode, load_opcode in pairs:
                store = _parse_stack_transfer(lines[index], store_opcode)
                load = _parse_stack_transfer(lines[index + 1], load_opcode)
                if store is None or load is None:
                    continue
                store_reg, store_offset = store
                load_reg, load_offset = load
                move = _forward_stack_load_move(load_opcode, load_reg, store_reg)
                if store_offset == load_offset and move is not None:
                    out.append(lines[index])
                    if move:
                        out.append(move)
                    index += 2
                    break
            else:
                out.append(lines[index])
                index += 1
                continue
            continue
        out.append(lines[index])
        index += 1
    return out


def _parse_any_stack_load(line: str) -> tuple[str, str] | None:
    for opcode in ("ldur", "ldurb"):
        parsed = _parse_stack_transfer(line, opcode)
        if parsed is not None:
            return parsed
    return None


def _forward_one_intervening_stack_store_load(lines: list[str]) -> list[str]:
    out: list[str] = []
    pairs = (("stur", "ldur"), ("sturb", "ldurb"))
    index = 0
    while index < len(lines):
        if index + 2 < len(lines):
            middle_load = _parse_any_stack_load(lines[index + 1])
            if middle_load is not None:
                middle_reg, middle_offset = middle_load
                for store_opcode, load_opcode in pairs:
                    store = _parse_stack_transfer(lines[index], store_opcode)
                    load = _parse_stack_transfer(lines[index + 2], load_opcode)
                    if store is None or load is None:
                        continue
                    store_reg, store_offset = store
                    load_reg, load_offset = load
                    move = _forward_stack_load_move(load_opcode, load_reg, store_reg)
                    if (
                        store_offset == load_offset
                        and middle_offset != store_offset
                        and middle_reg not in ("x29", "w29", "fp")
                        and _register_alias_key(middle_reg)
                        != _register_alias_key(store_reg)
                        and move is not None
                    ):
                        out.append(lines[index])
                        out.append(lines[index + 1])
                        if move:
                            out.append(move)
                        index += 3
                        break
                else:
                    out.append(lines[index])
                    index += 1
                    continue
                continue
        out.append(lines[index])
        index += 1
    return out


def _parse_cset(line: str) -> tuple[str, str] | None:
    prefix = "  cset "
    if not line.startswith(prefix):
        return None
    rest = line[len(prefix) :]
    reg, sep, cond = rest.partition(", ")
    if not sep or not reg.startswith("w"):
        return None
    return reg, cond


def _parse_and_byte_forward(line: str) -> tuple[str, str] | None:
    prefix = "  and "
    if not line.startswith(prefix) or not line.endswith(", #0xff"):
        return None
    rest = line[len(prefix) : -len(", #0xff")]
    try:
        dest_reg, src_reg = rest.split(", ", 1)
    except ValueError:
        return None
    if not dest_reg.startswith("w") or not src_reg.startswith("w"):
        return None
    return dest_reg, src_reg


def _parse_cond_zero_branch(line: str) -> tuple[str, str, str] | None:
    if line.startswith("  cbz "):
        opcode = "cbz"
        rest = line[len("  cbz ") :]
    elif line.startswith("  cbnz "):
        opcode = "cbnz"
        rest = line[len("  cbnz ") :]
    else:
        return None
    try:
        reg, target = rest.split(", ", 1)
    except ValueError:
        return None
    if not reg.startswith(("w", "x")):
        return None
    return opcode, reg, target


def _fold_forwarded_cset_branch(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 3 < len(lines):
            cset = _parse_cset(lines[index])
            store = _parse_stack_transfer(lines[index + 1], "sturb")
            forwarded = _parse_and_byte_forward(lines[index + 2])
            branch = _parse_cond_zero_branch(lines[index + 3])
            if (
                cset is not None
                and store is not None
                and forwarded is not None
                and branch is not None
            ):
                cset_reg, _cset_cond = cset
                store_reg, _store_offset = store
                forwarded_reg, forwarded_src = forwarded
                opcode, branch_reg, branch_target = branch
                if (
                    store_reg == cset_reg
                    and forwarded_src == cset_reg
                    and forwarded_reg == cset_reg
                    and branch_reg == forwarded_reg
                ):
                    out.append(lines[index])
                    out.append(lines[index + 1])
                    out.append(f"  {opcode} {cset_reg}, {branch_target}")
                    index += 4
                    continue
        out.append(lines[index])
        index += 1
    return out


def _parse_zero_movz(line: str) -> str | None:
    prefix = "  movz "
    if not line.startswith(prefix):
        return None
    parts = line[len(prefix) :].split(", ")
    if len(parts) not in (2, 3):
        return None
    reg = parts[0]
    if not reg.startswith(("w", "x")):
        return None
    if parts[1] != "#0":
        return None
    if len(parts) == 3 and parts[2] != "lsl #0":
        return None
    return reg


def _is_aarch64_scratch_reg(reg: str) -> bool:
    if len(reg) < 2 or reg[0] not in ("w", "x"):
        return False
    try:
        index = int(reg[1:])
    except ValueError:
        return False
    return 9 <= index <= 15


def _zero_reg_for(reg: str) -> str | None:
    if reg.startswith("w"):
        return "wzr"
    if reg.startswith("x"):
        return "xzr"
    return None


def _parse_store_source(line: str) -> tuple[str, str, str] | None:
    stripped = line[2:] if line.startswith("  ") else ""
    for opcode in ("stur", "str", "sturb", "strb"):
        prefix = f"{opcode} "
        if not stripped.startswith(prefix):
            continue
        rest = stripped[len(prefix) :]
        try:
            reg, addr = rest.split(", ", 1)
        except ValueError:
            return None
        return opcode, reg, addr
    return None


def _replace_store_source(line: str, source_reg: str) -> str | None:
    parsed = _parse_store_source(line)
    if parsed is None:
        return None
    opcode, _old_reg, addr = parsed
    return f"  {opcode} {source_reg}, {addr}"


def _tokens_for_reg_scan(text: str) -> list[str]:
    cleaned = []
    for ch in text:
        if ch.isalnum() or ch == "_":
            cleaned.append(ch)
        else:
            cleaned.append(" ")
    return "".join(cleaned).split()


def _reg_aliases(reg: str) -> tuple[str, ...]:
    if len(reg) < 2 or reg[0] not in ("w", "x"):
        return (reg,)
    number = reg[1:]
    if not number.isdigit():
        return (reg,)
    if reg.startswith("w"):
        return (reg, "x" + number)
    return (reg, "w" + number)


def _line_defines_reg(line: str, reg: str) -> bool:
    if not line.startswith("  "):
        return False
    stripped = line[2:]
    if not stripped or stripped.startswith(("b ", "b.", "bl ", "cbz ", "cbnz ")):
        return False
    opcode, sep, rest = stripped.partition(" ")
    if not sep:
        return False
    lse_kind = lse_atomic_kind(opcode)
    if lse_kind:
        # LD<op>/SWP write their second register; CAS writes its first.
        first, _sep, after = rest.partition(", ")
        second, _sep2, _address = after.partition(", ")
        return (second if lse_kind == 1 else first) == reg
    if opcode in (
        "cmp",
        "cmn",
        "tst",
        "fcmp",
        "ret",
        "br",
        "blr",
        "tbz",
        "tbnz",
        "stur",
        "str",
        # Release stores consume their first register operand just like the
        # ordinary store forms above.  Treating ``stlr w10, [x9]`` as a
        # definition of w10 lets the move/store peepholes delete the move
        # which produced w10, leaving the atomic store with a stale value.
        "stlr",
        "sturb",
        "strb",
        "stlrb",
        "sturh",
        "strh",
        "stlrh",
        "stp",
    ):
        return False
    dest, _sep, _tail = rest.partition(", ")
    return dest == reg


def _line_uses_reg(line: str, reg: str) -> bool:
    if not line.startswith("  "):
        return False
    stripped = line[2:]
    opcode, sep, rest = stripped.partition(" ")
    if not sep:
        return reg in _tokens_for_reg_scan(stripped)
    lse_kind = lse_atomic_kind(opcode)
    if lse_kind:
        # LD<op>/SWP read Rs and the address, never their Rt; CAS reads all.
        first, _sep, after = rest.partition(", ")
        _second, _sep2, address = after.partition(", ")
        used = first + " " + address if lse_kind == 1 else rest
        return reg in _tokens_for_reg_scan(used)
    # These partial writes preserve bits from the previous destination.  They
    # define it and use it, including when the scan observes its W/X alias.
    # Treating the destination as write-only can delete its initialization.
    if opcode not in ("movk", "bfi", "bfxil") and _line_defines_reg(line, reg):
        _dest, sep2, tail = rest.partition(", ")
        return bool(sep2) and reg in _tokens_for_reg_scan(tail)
    return reg in _tokens_for_reg_scan(rest)


def _line_defines_reg_alias(line: str, reg: str) -> bool:
    return any(_line_defines_reg(line, alias) for alias in _reg_aliases(reg))


def _line_uses_reg_alias(line: str, reg: str) -> bool:
    return any(_line_uses_reg(line, alias) for alias in _reg_aliases(reg))


_REG_SCAN_ORIGINAL_USES_ALIAS = _line_uses_reg_alias
_REG_SCAN_ORIGINAL_DEFINES_ALIAS = _line_defines_reg_alias
_REG_SCAN_ORIGINAL_USES = _line_uses_reg
_REG_SCAN_ORIGINAL_DEFINES = _line_defines_reg
_REG_SCAN_ORIGINAL_ALIASES = _reg_aliases
_REG_SCAN_ORIGINAL_TOKENS = _tokens_for_reg_scan


def _line_reg_alias_effect(line: str, reg: str) -> int:
    """Return use (1), otherwise definition (2), otherwise neither (0).

    The ordinary scratch scan needs both W/X aliases and use-before-def.
    Parse one line once, without retaining tokens across lines or passes.
    Direct helpers and replaced readers retain their original call order.
    """
    if (
        type(line) is not str or type(reg) is not str
        or _line_uses_reg_alias is not _REG_SCAN_ORIGINAL_USES_ALIAS
        or _line_defines_reg_alias is not _REG_SCAN_ORIGINAL_DEFINES_ALIAS
        or _line_uses_reg is not _REG_SCAN_ORIGINAL_USES
        or _line_defines_reg is not _REG_SCAN_ORIGINAL_DEFINES
        or _reg_aliases is not _REG_SCAN_ORIGINAL_ALIASES
        or _tokens_for_reg_scan is not _REG_SCAN_ORIGINAL_TOKENS
    ):
        if _line_uses_reg_alias(line, reg):
            return 1
        if _line_defines_reg_alias(line, reg):
            return 2
        return 0
    if not line.startswith("  "):
        return 0
    aliases = _reg_aliases(reg)
    stripped = line[2:]
    opcode, sep, rest = stripped.partition(" ")
    if not sep:
        tokens = _tokens_for_reg_scan(stripped)
        for alias in aliases:
            if alias in tokens:
                return 1
        return 0

    defines = False
    tail = ""
    lse_kind = lse_atomic_kind(opcode)
    if lse_kind:
        # Exactly _line_uses_reg/_line_defines_reg for the LSE operand roles:
        # LD<op>/SWP read Rs and the address and write Rt; CAS reads all.
        first, _sep, after = rest.partition(", ")
        second, _sep2, address = after.partition(", ")
        defines = (second if lse_kind == 1 else first) in aliases
        source = first + " " + address if lse_kind == 1 else rest
    else:
        # Exactly the definition predicate of _line_defines_reg, including its
        # conservative treatment of branch prefixes and release stores.
        if (
            stripped
            and not stripped.startswith(("b ", "b.", "bl ", "cbz ", "cbnz "))
            and opcode not in (
                "cmp", "cmn", "tst", "fcmp", "ret", "br", "blr", "tbz", "tbnz",
                "stur", "str", "stlr", "sturb", "strb", "stlrb", "sturh", "strh",
                "stlrh", "stp",
            )
        ):
            dest, sep2, tail = rest.partition(", ")
            defines = dest in aliases
            if not sep2:
                tail = ""
        # A defining first operand equals exactly one alias, so removing it
        # cannot hide the other alias. Partial writes must still read it.
        source = tail if defines and opcode not in ("movk", "bfi", "bfxil") else rest
    tokens = _tokens_for_reg_scan(source)
    for alias in aliases:
        if alias in tokens:
            return 1
    return 2 if defines else 0


def _can_drop_zero_mov_after_store(
    lines: list[str], start_index: int, reg: str
) -> bool:
    index = start_index
    while index < len(lines):
        line = lines[index]
        if (
            _local_label_name(line) is not None
            or _is_function_label(line)
            or line.startswith(".")
            or line.startswith(
                ("  b ", "  b.", "  bl ", "  cbz ", "  cbnz ", "  ret",
                 "  br ", "  blr ", "  tbz ", "  tbnz ")
            )
        ):
            return False
        effect = _line_reg_alias_effect(line, reg)
        if effect == 1:
            return False
        if effect == 2:
            return True
        index += 1
    return True


def _store_address_uses_reg(address: str, reg: str) -> bool:
    tokens = _tokens_for_reg_scan(address)
    return any(alias in tokens for alias in _reg_aliases(reg))


def _store_replacement_safe(address: str, reg: str) -> bool:
    if reg in ("sp", "wsp"):
        return False
    if address.endswith("!") or "]," in address:
        tokens = _tokens_for_reg_scan(address)
        if tokens and tokens[0] in _reg_aliases(reg):
            return False
    return True


def _fold_zero_store_source(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            zero_reg = _parse_zero_movz(lines[index])
            store = _parse_store_source(lines[index + 1])
            if zero_reg is not None and store is not None:
                _opcode, store_reg, _addr = store
                replacement_reg = _zero_reg_for(zero_reg)
                if (
                    replacement_reg is not None
                    and store_reg == zero_reg
                    and _is_aarch64_scratch_reg(zero_reg)
                    and not _store_address_uses_reg(_addr, zero_reg)
                    and _can_drop_zero_mov_after_store(lines, index + 2, zero_reg)
                ):
                    out.append(
                        _replace_store_source(lines[index + 1], replacement_reg)
                        or lines[index + 1]
                    )
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _parse_reg_mov(line: str) -> tuple[str, str] | None:
    prefix = "  mov "
    if not line.startswith(prefix):
        return None
    try:
        dest, src = line[len(prefix) :].split(", ", 1)
    except ValueError:
        return None
    if not dest.startswith(("w", "x")) or not src.startswith(("w", "x")):
        return None
    if dest[0] != src[0] or dest == src:
        return None
    return dest, src


def _fold_mov_store_source(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            move = _parse_reg_mov(lines[index])
            store = _parse_store_source(lines[index + 1])
            if move is not None and store is not None:
                dest_reg, src_reg = move
                _opcode, store_reg, _addr = store
                if (
                    store_reg == dest_reg
                    and _is_aarch64_scratch_reg(dest_reg)
                    and not _store_address_uses_reg(_addr, dest_reg)
                    and _store_replacement_safe(_addr, src_reg)
                    and _can_drop_zero_mov_after_store(lines, index + 2, dest_reg)
                ):
                    out.append(
                        _replace_store_source(lines[index + 1], src_reg)
                        or lines[index + 1]
                    )
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _parse_cmp_reg(line: str) -> tuple[str, str] | None:
    prefix = "  cmp "
    if not line.startswith(prefix):
        return None
    try:
        lhs, rhs = line[len(prefix) :].split(", ", 1)
    except ValueError:
        return None
    if not lhs.startswith(("w", "x")) or not rhs.startswith(("w", "x")):
        return None
    if lhs[0] != rhs[0]:
        return None
    return lhs, rhs


def _fold_zero_compare_immediate(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            zero_reg = _parse_zero_movz(lines[index])
            cmp_regs = _parse_cmp_reg(lines[index + 1])
            if zero_reg is not None and cmp_regs is not None:
                lhs, rhs = cmp_regs
                # Folding away the `movz reg, #0` is only sound when nothing
                # after the compare still reads that register. A min/max
                # intrinsic emits `movz w10,#0; cmp w9,w10; csel w11,w9,w10,cc`
                # — dropping the movz here would leave the csel reading an
                # undefined w10. Mirror the liveness guard used by
                # _fold_mov_compare_source.
                if (
                    rhs == zero_reg
                    and lhs != zero_reg
                    and lhs not in ("xzr", "wzr")
                    and _can_drop_zero_mov_after_store(lines, index + 2, zero_reg)
                ):
                    out.append(f"  cmp {lhs}, #0")
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _fold_mov_compare_source(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            move = _parse_reg_mov(lines[index])
            cmp_regs = _parse_cmp_reg(lines[index + 1])
            if move is not None and cmp_regs is not None:
                dest_reg, src_reg = move
                lhs, rhs = cmp_regs
                if (
                    _is_aarch64_scratch_reg(dest_reg)
                    and (lhs == dest_reg or rhs == dest_reg)
                    and not (rhs == dest_reg and src_reg == "wsp")
                    and _can_drop_zero_mov_after_store(lines, index + 2, dest_reg)
                ):
                    if lhs == dest_reg:
                        lhs = src_reg
                    if rhs == dest_reg:
                        rhs = src_reg
                    out.append(f"  cmp {lhs}, {rhs}")
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _branch_false_path_does_not_use_reg(lines: list[str], start_index: int) -> bool:
    index = start_index
    while index < len(lines) and not lines[index]:
        index += 1
    if index >= len(lines):
        return True
    return lines[index].startswith(("  b ", "  ret"))


def _fold_mov_zero_branch_source(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            move = _parse_reg_mov(lines[index])
            branch = _parse_cond_zero_branch(lines[index + 1])
            if move is not None and branch is not None:
                dest_reg, src_reg = move
                opcode, branch_reg, target = branch
                if (
                    branch_reg == dest_reg
                    and dest_reg.startswith("w")
                    and src_reg.startswith("w")
                    and src_reg != "wsp"
                    and _is_aarch64_scratch_reg(dest_reg)
                    and _branch_false_path_does_not_use_reg(lines, index + 2)
                ):
                    out.append(lines[index])
                    out.append(f"  {opcode} {src_reg}, {target}")
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _parse_three_operand_arith(line: str) -> tuple[str, str, str, str] | None:
    if not line.startswith("  "):
        return None
    stripped = line[2:]
    opcode, sep, rest = stripped.partition(" ")
    if not sep or opcode not in ("add", "sub"):
        return None
    try:
        dest, lhs, rhs = rest.split(", ", 2)
    except ValueError:
        return None
    if not dest.startswith(("w", "x")) or not lhs.startswith(("w", "x")):
        return None
    if dest[0] != lhs[0]:
        return None
    return opcode, dest, lhs, rhs


def _fold_mov_arith_self_update(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            move = _parse_reg_mov(lines[index])
            arith = _parse_three_operand_arith(lines[index + 1])
            if move is not None and arith is not None:
                scratch, src_reg = move
                opcode, dest, lhs, rhs = arith
                if (
                    dest == scratch
                    and lhs == scratch
                    and _is_aarch64_scratch_reg(scratch)
                    and scratch not in _tokens_for_reg_scan(rhs)
                ):
                    out.append(f"  {opcode} {dest}, {src_reg}, {rhs}")
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _scratch_dead_after(lines: list[str], start_index: int, reg: str) -> bool:
    """Whether scratch ``reg`` (x9-x15) is dead from ``start_index`` on.

    Like ``_can_drop_zero_mov_after_store``, but a direct call or a return also
    ends the scan: AAPCS64 makes x9-x15 caller-saved temporaries that never
    carry arguments, so nothing after ``bl sym`` or ``ret`` reads the old
    value.  Indirect calls, branches and labels stay conservative."""
    index = start_index
    while index < len(lines):
        line = lines[index]
        if (
            _local_label_name(line) is not None
            or _is_function_label(line)
            or line.startswith(".")
        ):
            return False
        if line.startswith(("  bl ", "  ret")):
            return True
        if line.startswith(
            ("  b ", "  b.", "  cbz ", "  cbnz ", "  tbz ", "  tbnz ", "  blr ", "  br ")
        ):
            return False
        effect = _line_reg_alias_effect(line, reg)
        if effect == 1:
            return False
        if effect == 2:
            return True
        index += 1
    return True


# Instructions whose first operand is a pure destination (never read, the only
# register written), so the destination can be renamed without changing what
# the instruction computes.  ``movk``/``bfi``/``bfxil`` read their destination
# and ``ldp``/pre-index forms write more than one register: never renamed.
_DEST_RENAMEABLE_OPCODES = frozenset(
    {
        "add", "adds", "sub", "subs", "adrp", "orr", "orn", "and", "ands",
        "eor", "eon", "bic", "mul", "madd", "msub", "smulh", "umulh", "sdiv",
        "udiv", "lsl", "lsr", "asr", "ror", "lslv", "lsrv", "asrv", "neg",
        "negs", "mvn", "sxtw", "sxth", "sxtb", "uxtb", "uxth", "ubfx", "sbfx",
        "ubfiz", "sbfiz", "csel", "csinc", "csinv", "csneg", "cset", "csetm",
        "cinc", "ldr", "ldur", "ldrb", "ldurb", "ldrh", "ldurh", "ldrsw",
        "ldursw", "ldrsb", "ldursb", "ldrsh", "ldursh", "mov", "movz", "movn",
        "fmov", "fcvtzs", "fcvtzu", "clz",
    }
)


def _rename_destination(line: str, reg: str, new_reg: str) -> str | None:
    """``line`` with its pure destination ``reg`` renamed to ``new_reg``."""
    if not line.startswith("  "):
        return None
    opcode, sep, rest = line[2:].partition(" ")
    if not sep or opcode not in _DEST_RENAMEABLE_OPCODES:
        return None
    dest, sep2, tail = rest.partition(", ")
    if dest != reg or not sep2:
        return None
    if tail.endswith("]!") or ("], #" in tail):
        # Pre/post-index loads also write their base register.
        return None
    return "  " + opcode + " " + new_reg + ", " + tail


def _register_number(text: str, prefix: str) -> int:
    """``prefix`` + decimal register number (``w3`` -> 3), else -1."""
    if len(text) < 2 or not text.startswith(prefix) or not text[1:].isdigit():
        return -1
    return int(text[1:])


def _plain_memory_operand(text: str) -> bool:
    """``[xB]`` or ``[xB, #imm]`` with a decimal immediate, nothing else."""
    if not text.startswith("[x") or not text.endswith("]"):
        return False
    inner = text[1:-1]
    base, sep, offset = inner.partition(", ")
    if _register_number(base, "x") < 0:
        return False
    if not sep:
        return True
    if not offset.startswith("#"):
        return False
    digits = offset[2:] if offset.startswith("#-") else offset[1:]
    return digits.isdigit()


def _fold_sign_extending_load(lines: list[str]) -> list[str]:
    """``ldr wN, [xB{, #imm}]`` + ``sxtw xM, wN`` -> ``ldrsw xM, [...]``.

    ``ldur`` becomes ``ldursw``. With M == N the register state is the same;
    otherwise wN must be a scratch register dead after the pair. The typed
    counterpart is ``fold_sign_extending_load``; both admit only an x base
    with a plain immediate (no relocated offset, no writeback, no sp)."""
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if index + 1 < len(lines) and line.startswith(("  ldr w", "  ldur w")):
            opcode, _sep, rest = line[2:].partition(" ")
            narrow_text, _sep2, memory = rest.partition(", ")
            narrow = _register_number(narrow_text, "w")
            following = lines[index + 1]
            if narrow >= 0 and _plain_memory_operand(memory) and following.startswith("  sxtw x"):
                wide_text, _sep3, source_text = following[len("  sxtw "):].partition(", ")
                wide = _register_number(wide_text, "x")
                if wide >= 0 and source_text == narrow_text and (
                    narrow == wide
                    or (
                        _is_aarch64_scratch_reg(narrow_text)
                        and _scratch_dead_after(lines, index + 2, narrow_text)
                    )
                ):
                    signed = "ldrsw" if opcode == "ldr" else "ldursw"
                    out.append("  " + signed + " " + wide_text + ", " + memory)
                    index += 2
                    continue
        out.append(line)
        index += 1
    return out


def _fold_scratch_def_into_move(lines: list[str]) -> list[str]:
    """``op x9, ...`` + ``mov xD, x9`` -> ``op xD, ...`` when x9 is dead after.

    The allocator materializes values in scratch registers and then copies
    them to their home register; computing straight into the home register
    removes the copy.  Folds cascade (``mov x11, x9; mov x19, x11``) because the
    rewritten line is re-examined against the next move."""
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        move = _parse_reg_mov(line)
        if move is not None and out:
            dest_reg, src_reg = move
            if (
                _is_aarch64_scratch_reg(src_reg)
                and dest_reg[1:] not in ("sp", "zr")
                and _scratch_dead_after(lines, index + 1, src_reg)
            ):
                renamed = _rename_destination(out[-1], src_reg, dest_reg)
                if renamed is not None:
                    if dest_reg.startswith("x") and renamed == "  mov " + dest_reg + ", " + dest_reg:
                        out.pop()
                    else:
                        out[-1] = renamed
                    index += 1
                    continue
        out.append(line)
        index += 1
    return out


def _fold_mov_mov_chain(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            first = _parse_reg_mov(lines[index])
            second = _parse_reg_mov(lines[index + 1])
            if first is not None and second is not None:
                scratch, src_reg = first
                dst_reg, second_src = second
                if (
                    second_src == scratch
                    and _is_aarch64_scratch_reg(scratch)
                    and _scratch_dead_after(lines, index + 2, scratch)
                ):
                    replacement = _forward_move(dst_reg, src_reg)
                    if replacement is not None:
                        if replacement:
                            out.append(replacement)
                        index += 2
                        continue
        out.append(lines[index])
        index += 1
    return out


def _fold_zero_test_branch(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 1 < len(lines):
            zero_reg = _parse_zero_movz(lines[index])
            branch = _parse_cond_zero_branch(lines[index + 1])
            if zero_reg is not None and branch is not None:
                opcode, branch_reg, target = branch
                if branch_reg == zero_reg:
                    if opcode == "cbz":
                        out.append(lines[index])
                        out.append(f"  b {target}")
                    else:
                        out.append(lines[index])
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


def _invert_aarch64_cc(cond: str) -> str | None:
    mapping = {
        "eq": "ne",
        "ne": "eq",
        "lt": "ge",
        "le": "gt",
        "gt": "le",
        "ge": "lt",
        "lo": "hs",
        "ls": "hi",
        "hi": "ls",
        "hs": "lo",
        "mi": "pl",
        "pl": "mi",
        "vs": "vc",
        "vc": "vs",
    }
    return mapping.get(cond)


# Byte reach of a conditional branch's signed word offset: tbz/tbnz carry
# 14 bits, b.cond/cbz/cbnz 19.  An offset reaches [-reach, reach - 4].
_TEST_BRANCH_REACH = 1 << 15
_CONDITIONAL_BRANCH_REACH = 1 << 20


def _text_line_size_bound(stripped: str) -> int:
    """At most how many bytes one assembly line places in its section."""
    if not stripped or stripped.endswith(":"):
        return 0
    if not stripped.startswith("."):
        return 4
    parts = stripped.split(None, 1)
    directive = parts[0]
    argument = parts[1] if len(parts) > 1 else ""
    items = argument.count(",") + 1
    if directive in (".quad", ".8byte", ".xword"):
        return 8 * items
    if directive in (".long", ".4byte", ".word", ".inst"):
        return 4 * items
    if directive in (".short", ".2byte", ".hword"):
        return 2 * items
    if directive == ".byte":
        return items
    if directive in (".ascii", ".asciz", ".string"):
        return len(argument)
    if directive in (".p2align", ".align", ".space", ".zero", ".skip"):
        word = argument.split(",", 1)[0].strip()
        if not word.isdigit():
            return 1 << 16
        value = int(word)
        if directive in (".p2align", ".align"):
            return 1 << min(value, 16)
        return value
    return 0


def _text_section_switch(stripped: str) -> int:
    """1 entering an instruction section, 0 entering another, -1 neither."""
    if stripped == ".text":
        return 1
    if stripped.startswith(".section "):
        return 1 if stripped[len(".section "):].startswith("__TEXT,__text") else 0
    if stripped in (".data", ".const", ".cstring", ".const_data", ".bss"):
        return 0
    return -1


def _far_branch_rewrite(
    stripped: str, label: str,
) -> tuple[str, str] | None:
    """``(opposite branch over the next word, target)`` for a conditional
    branch to a label, else None.  ``b.al`` has no opposite and is left."""
    head = stripped.split(None, 1)
    if len(head) != 2:
        return None
    opcode, operand_text = head
    operands = [operand.strip() for operand in operand_text.split(",")]
    target = operands[-1]
    if opcode in ("tbz", "tbnz") and len(operands) == 3:
        inverse = "tbnz" if opcode == "tbz" else "tbz"
        return f"  {inverse} {operands[0]}, {operands[1]}, {label}", target
    if opcode in ("cbz", "cbnz") and len(operands) == 2:
        inverse = "cbnz" if opcode == "cbz" else "cbz"
        return f"  {inverse} {operands[0]}, {label}", target
    if opcode.startswith("b.") and len(operands) == 1:
        inverse = _invert_aarch64_cc(opcode[2:])
        if inverse is None:
            return None
        return f"  b.{inverse} {label}", target
    return None


def relax_far_branches_for_system_assembler(asm_text: str) -> str:
    """Rewrite conditional branches the system assembler cannot encode.

    pcc's own assembler relaxes a conditional branch whose local target is
    out of reach (arm64_encode._relax_conditional_branches).  The system
    assembler of the PCC_SELF_LINK=cc and PCC_SELF_OBJ=system-as routes does
    not: it stops with "fixup value out of range".  A protobuf decoder
    function placed a ``tbz`` slow path 40 KiB away, past the 32 KiB reach.
    Such a branch becomes the opposite condition over an unconditional
    ``b``, which reaches 128 MiB:

        tbz x5, #0, L_far    ->    tbnz x5, #0, L_pcc_far_branch_0
                                   b L_far
                                 L_pcc_far_branch_0:

    Distances are upper bounds (_text_line_size_bound), so a branch left
    alone is in reach; one rewritten without need costs a word.  Each
    rewrite moves later code, so the scan repeats until nothing changes.
    """
    if "  tb" not in asm_text and "  cb" not in asm_text and "  b." not in asm_text:
        return asm_text
    lines = asm_text.split("\n")
    labels: set[str] = set()
    for line in lines:
        if line.endswith(":") and not line.startswith((" ", "\t")):
            labels.add(line[:-1])
    serial = 0
    changed = True
    while changed:
        changed = False
        offsets: dict[str, int] = {}
        line_offsets: list[int] = []
        in_text = False
        offset = 0
        for line in lines:
            stripped = line.strip()
            switch = _text_section_switch(stripped)
            if switch >= 0:
                in_text = switch == 1
            line_offsets.append(offset if in_text else -1)
            if not in_text:
                continue
            if stripped.endswith(":") and not line.startswith((" ", "\t")):
                offsets[stripped[:-1]] = offset
            offset += _text_line_size_bound(stripped)
        out: list[str] = []
        for index, line in enumerate(lines):
            at = line_offsets[index]
            stripped = line.strip()
            if at < 0 or not stripped or stripped[0] not in "tcb":
                out.append(line)
                continue
            while "L_pcc_far_branch_" + str(serial) in labels:
                serial += 1
            label = "L_pcc_far_branch_" + str(serial)
            rewrite = _far_branch_rewrite(stripped, label)
            if rewrite is None or rewrite[1] not in offsets:
                out.append(line)
                continue
            reach = _TEST_BRANCH_REACH if stripped.startswith("tb") else _CONDITIONAL_BRANCH_REACH
            distance = offsets[rewrite[1]] - at
            if -reach < distance < reach - 4:
                out.append(line)
                continue
            labels.add(label)
            serial += 1
            out.append(rewrite[0])
            out.append("  b " + rewrite[1])
            out.append(label + ":")
            changed = True
        lines = out
    return "\n".join(lines)


def _fold_cset_zero_branch(lines: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 3 < len(lines) and (
            lines[index].startswith("  cmp ") or lines[index].startswith("  fcmp ")
        ):
            cset = _parse_cset(lines[index + 1])
            store = _parse_stack_transfer(lines[index + 2], "sturb")
            branch = _parse_cond_zero_branch(lines[index + 3])
            if cset is not None and store is not None and branch is not None:
                cset_reg, cset_cond = cset
                store_reg, _store_offset = store
                opcode, branch_reg, branch_target = branch
                branch_cond = cset_cond
                if opcode == "cbz":
                    branch_cond = _invert_aarch64_cc(cset_cond) or ""
                if branch_cond and store_reg == cset_reg and branch_reg == cset_reg:
                    out.append(lines[index])
                    out.append(lines[index + 1])
                    out.append(lines[index + 2])
                    out.append(f"  b.{branch_cond} {branch_target}")
                    index += 4
                    continue
        out.append(lines[index])
        index += 1
    return out


def _parse_direct_cond_branch(line: str) -> tuple[str, str] | None:
    prefix = "  b."
    if not line.startswith(prefix):
        return None
    rest = line[len(prefix) :]
    cond, sep, target = rest.partition(" ")
    if not sep or not cond or not target:
        return None
    return cond, target


def _parse_uncond_branch(line: str) -> str | None:
    prefix = "  b "
    if not line.startswith(prefix):
        return None
    target = line[len(prefix) :]
    if not target:
        return None
    return target


def _parse_test_branch(line: str) -> tuple[str, str, str, str] | None:
    """``  tbz|tbnz reg, #bit, target`` -> (opcode, reg, bit, target)."""
    if line.startswith("  tbz "):
        opcode = "tbz"
        rest = line[len("  tbz "):]
    elif line.startswith("  tbnz "):
        opcode = "tbnz"
        rest = line[len("  tbnz "):]
    else:
        return None
    parts = rest.split(", ")
    if len(parts) != 3 or not parts[0].startswith(("w", "x")) or not parts[1].startswith("#"):
        return None
    return opcode, parts[0], parts[1], parts[2]


def _branch_target(line: str) -> str | None:
    zero_branch = _parse_cond_zero_branch(line)
    if zero_branch is not None:
        return zero_branch[2]
    test_branch = _parse_test_branch(line)
    if test_branch is not None:
        return test_branch[3]
    target = _parse_uncond_branch(line)
    if target is not None:
        return target
    parsed_cond = _parse_direct_cond_branch(line)
    if parsed_cond is not None:
        _cond, target = parsed_cond
        return target
    return None


def _retarget_branch(line: str, target: str) -> str:
    target_text = str(target)
    zero_branch = _parse_cond_zero_branch(line)
    if zero_branch is not None:
        opcode_text = str(zero_branch[0])
        reg_text = str(zero_branch[1])
        return "  " + opcode_text + " " + reg_text + ", " + target_text
    test_branch = _parse_test_branch(line)
    if test_branch is not None:
        return ("  " + str(test_branch[0]) + " " + str(test_branch[1]) + ", "
                + str(test_branch[2]) + ", " + target_text)
    if _parse_uncond_branch(line) is not None:
        return "  b " + target_text
    parsed_cond = _parse_direct_cond_branch(line)
    if parsed_cond is not None:
        cond_text = str(parsed_cond[0])
        return "  b." + cond_text + " " + target_text
    return line


def _is_function_label(line: str) -> bool:
    return bool(line) and not line.startswith((" ", ".", "L_")) and line.endswith(":")


def _drop_dead_cset_branch_stores_in_function(lines: list[str]) -> list[str]:
    loaded_offsets = {
        offset
        for line in lines
        for parsed in [_parse_stack_transfer(line, "ldurb")]
        if parsed is not None
        for _reg, offset in [parsed]
    }
    if not loaded_offsets:
        loaded_offsets = set()
    out: list[str] = []
    index = 0
    while index < len(lines):
        if index + 3 < len(lines) and (
            lines[index].startswith("  cmp ") or lines[index].startswith("  fcmp ")
        ):
            cset = _parse_cset(lines[index + 1])
            store = _parse_stack_transfer(lines[index + 2], "sturb")
            branch = _parse_direct_cond_branch(lines[index + 3])
            if cset is not None and store is not None and branch is not None:
                cset_reg, _cset_cond = cset
                store_reg, store_offset = store
                if store_reg == cset_reg and store_offset not in loaded_offsets:
                    out.append(lines[index])
                    out.append(lines[index + 1])
                    out.append(lines[index + 2])
                    out.append(lines[index + 3])
                    index += 4
                    continue
        out.append(lines[index])
        index += 1
    return out


def _drop_dead_cset_branch_stores(lines: list[str]) -> list[str]:
    out: list[str] = []
    current: list[str] = []
    in_function = False

    def flush_current() -> None:
        nonlocal current
        if not current:
            return
        out.extend(_drop_dead_cset_branch_stores_in_function(current))
        current = []

    for line in lines:
        if _is_function_label(line):
            if in_function:
                flush_current()
            else:
                out.extend(current)
                current = []
                in_function = True
            current.append(line)
            continue
        current.append(line)

    if in_function:
        flush_current()
    else:
        out.extend(current)
    return out


def _local_label_name(line: str) -> str | None:
    if line.startswith("L_") and line.endswith(":"):
        return line[:-1]
    return None


def _trampoline_targets(lines: list[str]) -> dict[str, str]:
    targets: dict[str, str] = {}
    index = 0
    while index < len(lines):
        label = _local_label_name(lines[index])
        if label is None:
            index += 1
            continue
        # Target-final stack-map anchors can legitimately be followed by a
        # single branch, but they describe a safepoint PC rather than an IR
        # trampoline block.  Threading/removing them loses the metadata record.
        if label.startswith("L_pcc_smap"):
            index += 1
            continue
        body: list[str] = []
        j = index + 1
        while j < len(lines):
            nxt = lines[j]
            if _local_label_name(nxt) is not None or _is_function_label(nxt):
                break
            if nxt.startswith("."):
                break
            if nxt:
                body.append(nxt)
            j += 1
        if len(body) == 1:
            target = _parse_uncond_branch(body[0])
            if target is not None and target != label:
                targets[label] = target
        index += 1
    return targets


def _falls_into_next_line(lines: list[str]) -> bool:
    """Whether control can run off the end of ``lines`` into what follows.

    Blocks may be entered by fallthrough (the terminator emitter omits a
    branch to the block laid out next), so an unreferenced trampoline is
    dead only when the code before it ends in an unconditional transfer.
    """
    index = len(lines) - 1
    while index >= 0 and not lines[index]:
        index -= 1
    if index < 0:
        return True
    return not lines[index].startswith(("  b ", "  br ", "  ret"))


def _thread_trampoline_branches(
    lines: list[str], metadata_labels: set[str] | None = None,
) -> list[str]:
    trampolines = _trampoline_targets(lines)
    if not trampolines:
        return lines
    from .self_backend_aarch64_typed_cfg import resolve_trampolines
    destinations = resolve_trampolines(trampolines)

    label_index: dict[str, int] = {}
    for index, line in enumerate(lines):
        label = _local_label_name(line)
        if label is not None:
            label_index[label] = index

    rewritten: list[str] = []
    for index, line in enumerate(lines):
        target = _branch_target(line)
        if target is None:
            rewritten.append(line)
            continue
        resolved = destinations.get(target, target)
        if resolved == target:
            rewritten.append(line)
            continue
        # Range guard: cbz/cbnz and tbz/tbnz reach +/-32KB (8192
        # instructions) and b.cond +/-1MB; threading a short trampoline hop
        # into a direct far branch overflows the fixup in huge functions
        # ("fixup value out of range"). Line distance conservatively
        # over-approximates instruction distance (labels/directives are 0
        # bytes), so skip the rewrite and keep the trampoline when the
        # resolved target is too far. Unconditional `b` reaches +/-128MB and
        # never needs the guard. The typed pass applies the same limits.
        limit = 0
        if _parse_cond_zero_branch(line) is not None or _parse_test_branch(line) is not None:
            limit = 6000
        elif _parse_direct_cond_branch(line) is not None:
            limit = 200000
        if limit:
            resolved_index = label_index.get(resolved)
            if resolved_index is None or abs(resolved_index - index) > limit:
                rewritten.append(line)
                continue
        rewritten.append(_retarget_branch(line, resolved))

    referenced = {
        target
        for line in rewritten
        for target in [_branch_target(line)]
        if target is not None
    }
    if metadata_labels is not None:
        referenced.update(metadata_labels)
    out: list[str] = []
    index = 0
    while index < len(rewritten):
        label = _local_label_name(rewritten[index])
        if (
            label is not None
            and label in trampolines
            and label not in referenced
            and not _falls_into_next_line(out)
        ):
            j = index + 1
            while j < len(rewritten):
                nxt = rewritten[j]
                if _local_label_name(nxt) is not None or _is_function_label(nxt):
                    break
                if nxt.startswith("."):
                    break
                j += 1
            index = j
            continue
        out.append(rewritten[index])
        index += 1
    return out


def _drop_fallthrough_uncond_branches(lines: list[str]) -> list[str]:
    """Drop ``b L_x`` when ``L_x`` labels the next instruction.

    Blank lines and plain local labels between the branch and ``L_x`` emit no
    code, so they do not block. Stack-map labels (their PCs must stay apart),
    function labels, directives and instructions do.
    """
    out: list[str] = []
    index = 0
    while index < len(lines):
        target = _parse_uncond_branch(lines[index])
        if target is None or not target.startswith("L_"):
            out.append(lines[index])
            index += 1
            continue
        j = index + 1
        found = False
        scanning = True
        while scanning and j < len(lines):
            if not lines[j]:
                j += 1
                continue
            label = _local_label_name(lines[j])
            if label == target:
                found = True
                scanning = False
            elif label is None or label.startswith("L_pcc_smap"):
                scanning = False
            else:
                j += 1
        if found:
            index += 1
            continue
        out.append(lines[index])
        index += 1
    return out


def _is_call_mnemonic(mnemonic: str) -> bool:
    return mnemonic == "bl" or mnemonic == "blr" or mnemonic.startswith("blra")


def _drop_loop_separator_nops(lines: list[str]) -> list[str]:
    """Drop a loop safepoint's separator ``nop`` after an ordinary instruction.

    The stack-map planner emits ``nop`` before each loop record label so the
    label never shares a PC with an earlier record, such as a call's return
    address. When the line before the ``nop`` is an instruction other than a
    call, the label already has its own PC, and the ``nop`` would only run on
    every backedge. After a label, a directive or a call it stays. Runs after
    every instruction-deleting pass; the stack-map encoder still rejects any
    two records at one PC.
    """
    out: list[str] = []
    previous_is_instruction = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if line == "  nop" and previous_is_instruction:
            j = index + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if (
                j < len(lines)
                and lines[j].startswith("L_pcc_smap_")
                and not lines[j].startswith("L_pcc_smap_end_")
                and lines[j].endswith(":")
            ):
                index += 1
                continue
        out.append(line)
        if line:
            previous_is_instruction = False
            if line.startswith("  ") and not line.startswith("  ."):
                mnemonic = line[2:].split(" ", 1)[0]
                previous_is_instruction = not _is_call_mnemonic(mnemonic)
        index += 1
    return out


def _first_cold_fallthrough_edge_ordinals(
    eligible_edges: list[tuple[str, str, str]],
) -> dict[str, int]:
    """Index the private ordered producer list without copying its triples."""
    first: dict[str, int] = {}
    edge_index = 0
    while edge_index < len(eligible_edges):
        source_label, _error_target, _success_target = eligible_edges[edge_index]
        if source_label not in first:
            first[source_label] = edge_index
        edge_index += 1
    return first


def _fold_cond_branch_to_fallthrough(
    lines: list[str],
    eligible_edges: list[tuple[str, str, str]],
    *,
    _owned_proof_index: dict[str, int] | None = None,
) -> list[str]:
    """Invert only IR-proven canonical error checks around a next block.

    ``eligible_edges`` comes from
    ``plan_aarch64_canonical_error_fallthroughs``.  Keeping that proof input
    mandatory prevents this textual peephole from changing ordinary branches
    that happen to have the same two-instruction assembly shape.
    """
    label_index: dict[str, int] = {}
    for idx, line in enumerate(lines):
        label = _local_label_name(line)
        if label is not None:
            label_index[label] = idx
    out: list[str] = []
    index = 0
    current_error_target = ""
    current_success_target = ""
    while index < len(lines):
        local_label = _local_label_name(lines[index])
        if local_label is not None:
            # Stack-map anchors identify safepoint PCs inside an IR block;
            # they do not begin a new control-flow block and therefore must
            # not discard the proof attached to the containing block.
            if not local_label.startswith("L_pcc_smap"):
                current_error_target = ""
                current_success_target = ""
                if _owned_proof_index is None:
                    for source_label, error_target, success_target in eligible_edges:
                        if local_label == source_label:
                            current_error_target = error_target
                            current_success_target = success_target
                            break
                else:
                    edge_index = _owned_proof_index.get(local_label, -1)
                    if edge_index >= 0:
                        _source_label, current_error_target, current_success_target = eligible_edges[edge_index]
        elif _is_function_label(lines[index]):
            current_error_target = ""
            current_success_target = ""
        if current_success_target and index + 1 < len(lines):
            else_target = _parse_uncond_branch(lines[index + 1])
            direct_branch = _parse_direct_cond_branch(lines[index])
            zero_branch = _parse_cond_zero_branch(lines[index])
            test_branch = _parse_test_branch(lines[index])
            if (
                else_target is not None
                and (direct_branch is not None or zero_branch is not None
                     or test_branch is not None)
            ):
                then_target = ""
                replacement = ""
                range_limit = 0
                if direct_branch is not None:
                    cond, then_target = direct_branch
                    inverse = _invert_aarch64_cc(cond)
                    if inverse is not None:
                        replacement = f"  b.{inverse} {else_target}"
                        range_limit = 200000
                elif zero_branch is not None:
                    opcode, reg, then_target = zero_branch
                    inverse_opcode = "cbnz" if opcode == "cbz" else "cbz"
                    replacement = f"  {inverse_opcode} {reg}, {else_target}"
                    range_limit = 200000
                elif test_branch is not None:
                    # Same guard as the typed pass; the encoder relaxes a
                    # tbz/tbnz beyond +/-32 KiB.
                    opcode, reg, bit_text, then_target = test_branch
                    inverse_opcode = "tbnz" if opcode == "tbz" else "tbz"
                    replacement = f"  {inverse_opcode} {reg}, {bit_text}, {else_target}"
                    range_limit = 200000
                j = index + 2
                while j < len(lines) and not lines[j]:
                    j += 1
                # Range guard: this rewrites a +/-128MB `b` into an imm19
                # b.cond or cbz/cbnz (both +/-1MB).  Line distance
                # conservatively over-approximates instruction distance.
                else_index = label_index.get(else_target)
                else_in_range = (
                    else_index is not None
                    and range_limit > 0
                    and abs(else_index - index) <= range_limit
                )
                if (
                    replacement
                    and then_target.startswith("L_")
                    and else_target.startswith("L_")
                    and then_target == current_success_target
                    and else_target == current_error_target
                    and else_in_range
                    and j < len(lines)
                    and _local_label_name(lines[j]) == then_target
                ):
                    out.append(replacement)
                    index += 2
                    continue
        out.append(lines[index])
        index += 1
    return out


_ORIGINAL_LEGACY_COND_FALLTHROUGH = _fold_cond_branch_to_fallthrough


def _fold_cond_branch_to_fallthrough_owned(
    lines: list[str],
    eligible_edges: list[tuple[str, str, str]],
) -> list[str]:
    return _fold_cond_branch_to_fallthrough(
        lines, eligible_edges,
        _owned_proof_index=_first_cold_fallthrough_edge_ordinals(eligible_edges),
    )


def _drop_unreferenced_empty_local_labels(
    lines: list[str], metadata_labels: set[str] | None = None,
) -> list[str]:
    referenced = {
        target
        for line in lines
        for target in [_branch_target(line)]
        if target is not None
    }
    if metadata_labels is not None:
        referenced.update(metadata_labels)
    out: list[str] = []
    index = 0
    while index < len(lines):
        label = _local_label_name(lines[index])
        # Precise-stackmap labels are consumed after all peepholes when final
        # PCs are calculated; they intentionally have no branch reference.
        # Treat them as externally referenced metadata anchors even when two
        # safepoints collapse to the same target-final instruction boundary.
        is_stack_map_anchor = label is not None and label.startswith(
            "L_pcc_smap"
        )
        if (
            label is not None
            and label not in referenced
            and not is_stack_map_anchor
        ):
            j = index + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if j < len(lines) and (
                _local_label_name(lines[j]) is not None or _is_function_label(lines[j])
            ):
                index += 1
                continue
        out.append(lines[index])
        index += 1
    return out


def _emit_function(
    func: ParsedFunction,
    stack_map_plan: FunctionStackMapPlan,
    native_sink: _NativeAArch64Emission | None = None,
    *,
    debug_plan: DebugFunctionPlan | None = None,
    phase_timing=None,
    frame_padding=(),
) -> list[str]:
    if phase_timing is not None:
        phase_start = phase_timing.start()
    lines = _prologue_emit_function_prologue(
        func, _MODULE_SYMBOLS, registers_prepared=True, padding=frame_padding,
        native_events=native_sink if native_sink is not None and native_sink.collecting_optimized else None,
    )
    if native_sink is not None:
        native_sink.extend(lines)
        lines = []
    kernel = get_indexed_function_kernel(func)
    if phase_timing is not None:
        phase_timing.add(12, phase_start)
    if debug_plan is not None and stack_map_plan.packed_records is None:
        raise BackendUnavailable("source debug requires the packed AArch64 emit path")
    if stack_map_plan.packed_records is not None and (
        not func.blocks or direct_instruction_capture_active() or debug_plan is not None
    ):
        # AArch64 plans are packed even for parsed/oracle inputs. Emit reloads
        # at their final position, never through an eagerly rendered line index.
        if native_sink is None:
            lines.extend(_emit_dense_indexed_function_blocks(func, kernel, stack_map_plan, debug_plan=debug_plan))
        else:
            _emit_dense_indexed_function_blocks(
                func, kernel, stack_map_plan, native_sink=native_sink, debug_plan=debug_plan,
            )
    elif not func.blocks:
        require_direct_instruction_capture_idle()
        lines.extend(
            emit_indexed_function_blocks(
                func,
                indexed_kernel=kernel,
                block_label=_block_label,
                emit_indexed_instruction=_emit_dense_indexed_instruction_parts,
                emit_indexed_terminator=_emit_dense_indexed_terminator,
                emit_indexed_error_edge=_emit_dense_indexed_error_edge,
                stack_map_plan=stack_map_plan,
            )
        )
    else:
        require_direct_instruction_capture_idle()
        blocks = func.aarch64_block_layout or func.blocks
        lines.extend(
            emit_function_blocks(
                func,
                block_label=_block_label,
                emit_instruction=_emit_instruction,
                emit_terminator=_emit_terminator,
                blocks=blocks,
                stack_map_plan=stack_map_plan,
                indexed_kernel=kernel,
                emit_indexed_instruction=_emit_indexed_instruction_parts,
                emit_indexed_terminator=_emit_indexed_terminator,
            )
        )
    if func.aarch64_gc_guards:
        from .self_backend_aarch64_gc_calls import emit_shared_gc_guards

        guards = emit_shared_gc_guards(func.aarch64_gc_guards, _MODULE_SYMBOLS)
        if native_sink is None:
            lines.extend(guards)
        else:
            native_sink.extend(guards)
    if native_sink is None:
        lines.append(stack_map_plan.end_label + ":")
    else:
        native_sink.append(stack_map_plan.end_label + ":")
    return lines


def _emit_instruction(
    func: ParsedFunction, block: ParsedBlock, instr: ParsedInstr
) -> list[str]:
    return _emit_instruction_parts(
        func, block, instr.kind, instr.data, instr.is_volatile
    )


def _emit_instruction_parts(
    func: ParsedFunction,
    block: ParsedBlock,
    kind: str,
    data: tuple,
    is_volatile: bool,
) -> list[str]:
    lines = emit_instruction_dispatch_parts(
        func,
        block,
        kind,
        data,
        emit_memory=_emit_memory_with_symbols,
        emit_compute=_emit_compute_with_symbols,
    )
    if is_volatile or kind in _MEMORY_PAIR_BARRIER_KINDS:
        return [
            AARCH64_MEMORY_PAIR_BARRIER_BEGIN,
            *lines,
            AARCH64_MEMORY_PAIR_BARRIER_END,
        ]
    return lines


def _emit_indexed_instruction_core(
    func: ParsedFunction,
    block_name: str,
    indexed_kernel: IndexedFunctionKernel,
    block_id: int,
    instruction_index: int,
    instruction_id: int,
    kind_id: int,
    data: int | tuple,
    is_volatile: bool,
) -> list[str]:
    instruction_fact: CompilerInt4 = indexed_kernel.instruction_fact_by_id(
        instruction_id,
    )
    pointer_override_ref = -1
    pointer_override_type = -1
    memory_offset = 0
    memory_index_ref = -1
    memory_index_shift = 0
    if kind_id == PARSED_INSTRUCTION_KIND_GEP:
        address: CompilerInt4 = adjacent_gep_memory_address(indexed_kernel, block_id, instruction_index)
        if address.first >= 0:
            return []
        register_address: CompilerInt4 = adjacent_gep_register_address(indexed_kernel, block_id, instruction_index)
        if register_address.third >= 0:
            return []
    elif (
        kind_id in (PARSED_INSTRUCTION_KIND_LOAD, PARSED_INSTRUCTION_KIND_STORE)
        and not is_volatile
        and (
            type(indexed_kernel) is not IndexedFunctionKernel
            or (
                # Both address matchers require a GEP in this block. Read
                # its kind once before projecting either pair of records.
                instruction_index > 0
                and indexed_kernel.instruction_metadata.get_unchecked(
                    (instruction_id - 1) * 4
                ) == PARSED_INSTRUCTION_KIND_GEP
            )
        )
    ):
        address: CompilerInt4 = adjacent_gep_memory_address(indexed_kernel, block_id, instruction_index - 1)
        if address.first >= 0:
            pointer_override_ref = address.second
            pointer_override_type = address.third
            memory_offset = address.fourth
        else:
            register_address: CompilerInt4 = adjacent_gep_register_address(
                indexed_kernel, block_id, instruction_index - 1,
            )
            if register_address.third >= 0:
                pointer_override_ref = register_address.first
                pointer_override_type = register_address.second
                memory_index_ref = register_address.third
                memory_index_shift = register_address.fourth
    # Compute lowering validates the destination slot before reading the
    # call header. Avoid a second slot lookup in memory lowering.
    lines = None
    if kind_id != PARSED_INSTRUCTION_KIND_CALL or type(indexed_kernel) is not IndexedFunctionKernel:
        lines = _memory_emit_instruction(
            func,
            kind_id,
            data,
            _MODULE_SYMBOLS,
            indexed_kernel=indexed_kernel,
            block_id=block_id,
            instruction_index=instruction_index,
            indexed_dest_id=instruction_fact.first,
            pointer_override_ref=pointer_override_ref,
            pointer_override_type=pointer_override_type,
            memory_offset=memory_offset,
            memory_index_ref=memory_index_ref,
            memory_index_shift=memory_index_shift,
        )
    if lines is None:
        lines = _compute_emit_instruction(
            func,
            kind_id,
            data,
            _MODULE_SYMBOLS,
            indexed_kernel=indexed_kernel,
            block_id=block_id,
            instruction_index=instruction_index,
            indexed_dest_id=instruction_fact.first,
            indexed_use_count=instruction_fact.second,
            indexed_use0=instruction_fact.third,
            indexed_use_tail=instruction_fact.fourth,
        )
    if lines is None:
        kind = PARSED_INSTRUCTION_KINDS[kind_id]
        raise BackendUnavailable(
            f"self backend hit unknown instruction kind in {func.name!r}/{block_name!r}: {kind}"
        )
    if is_volatile or kind_id in _MEMORY_PAIR_BARRIER_KIND_IDS:
        return [
            AARCH64_MEMORY_PAIR_BARRIER_BEGIN,
            *lines,
            AARCH64_MEMORY_PAIR_BARRIER_END,
        ]
    return lines


def _emit_indexed_instruction_parts(
    func: ParsedFunction,
    block: ParsedBlock,
    indexed_kernel: IndexedFunctionKernel,
    block_id: int,
    instruction_index: int,
    instruction_id: int,
    kind_id: int,
    data: int | tuple,
    is_volatile: bool,
) -> list[str]:
    return _emit_indexed_instruction_core(
        func,
        block.name,
        indexed_kernel,
        block_id,
        instruction_index,
        instruction_id,
        kind_id,
        data,
        is_volatile,
    )


def _after_last_call_part(parts: list[str]) -> int:
    """Index just past the last captured or textual call, or ``len(parts)``."""
    index = len(parts) - 1
    while index >= 0:
        if (
            parts[index] in (DIRECT_CALL_INSTRUCTION_PLACEHOLDER, DIRECT_INDIRECT_CALL_INSTRUCTION_PLACEHOLDER)
            or parts[index].lstrip().startswith(("bl ", "blr "))
        ):
            return index + 1
        index -= 1
    return len(parts)


def _emit_dense_indexed_instruction_parts(
    func: ParsedFunction,
    indexed_kernel: IndexedFunctionKernel,
    block_id: int,
    instruction_index: int,
    instruction_id: int,
    kind_id: int,
    data: int | tuple,
    is_volatile: bool,
) -> list[str]:
    return _emit_indexed_instruction_core(
        func,
        indexed_kernel.block_names[block_id],
        indexed_kernel,
        block_id,
        instruction_index,
        instruction_id,
        kind_id,
        data,
        is_volatile,
    )


def _emit_dense_indexed_error_edge(
    func: ParsedFunction,
    indexed_kernel: IndexedFunctionKernel,
    edge_id: int,
    cold_lines: list[str] | None = None,
    defer_cold_stub: bool = False,
) -> list[str]:
    return _terms_emit_inline_error_edge_indexed(
        func,
        kernel=indexed_kernel,
        edge_id=edge_id,
        module_symbols=_MODULE_SYMBOLS,
        cold_lines=cold_lines,
        defer_cold_stub=defer_cold_stub,
    )


def _emit_memory_with_symbols(func: ParsedFunction, kind: str, data) -> list[str]:
    return _memory_emit_instruction(
        func,
        _PARSED_INSTRUCTION_KIND_IDS[kind],
        data,
        _MODULE_SYMBOLS,
    )


def _emit_compute_with_symbols(func: ParsedFunction, kind: str, data) -> list[str]:
    return _compute_emit_instruction(
        func,
        _PARSED_INSTRUCTION_KIND_IDS[kind],
        data,
        _MODULE_SYMBOLS,
    )


def _emit_return_with_symbols(
    func: ParsedFunction,
    ret_type,
    value,
) -> list[str]:
    return _rets_emit_return_terminator(
        func,
        ret_type=ret_type,
        value=value,
        module_symbols=_MODULE_SYMBOLS,
    )


def _emit_branch_with_symbols(
    func: ParsedFunction,
    source_block: str,
    target: str,
) -> list[str]:
    return _terms_emit_branch_terminator(
        func,
        source_block=source_block,
        target=target,
        module_symbols=_MODULE_SYMBOLS,
    )


def _emit_cond_branch_with_symbols(
    func: ParsedFunction,
    block_name: str,
    cond_name: str,
    true_target: str,
    false_target: str,
) -> list[str]:
    return _terms_emit_cond_branch_terminator(
        func,
        block_name=block_name,
        cond_name=cond_name,
        true_target=true_target,
        false_target=false_target,
        module_symbols=_MODULE_SYMBOLS,
    )


def _emit_switch_with_symbols(
    func: ParsedFunction,
    block_name: str,
    value_type,
    value: str,
    default_target: str,
    cases,
) -> list[str]:
    return _terms_emit_switch_terminator(
        func,
        block_name=block_name,
        value_type=value_type,
        value=value,
        default_target=default_target,
        cases=cases,
        module_symbols=_MODULE_SYMBOLS,
    )


def _emit_terminator(
    func: ParsedFunction, block: ParsedBlock, term: ParsedInstr
) -> list[str]:
    return emit_terminator_dispatch(
        func,
        block,
        term,
        emit_ret_void=_terms_emit_epilogue,
        emit_ret=_emit_return_with_symbols,
        emit_br=_emit_branch_with_symbols,
        emit_br_cond=_emit_cond_branch_with_symbols,
        emit_switch=_emit_switch_with_symbols,
        emit_unreachable=_terms_emit_unreachable_terminator,
    )


def _emit_indexed_terminator_core(
    func: ParsedFunction,
    kernel: IndexedFunctionKernel,
    block_id: int,
    term: ParsedInstr | None,
    use_value_id: int,
    next_block_id: int = -1,
    direct_targets: bool = False,
) -> list[str]:
    header: CompilerInt4 = kernel.terminator_header(block_id)
    span: CompilerInt4 = kernel.terminator_span(block_id)
    kind_id = header.first
    if kind_id in (PARSED_INSTRUCTION_KIND_RET, PARSED_INSTRUCTION_KIND_RET_VOID):
        tail_call_id = aarch64_tail_call_id_for_block(func, block_id)
        if tail_call_id >= 0:
            tail_header: CompilerInt4 = kernel.call_header(tail_call_id)
            return _terms_emit_tail_epilogue(
                func, None if tail_header.third & CALL_FLAG_INDIRECT
                else asm_symbol_prevalidated(kernel.call_texts[tail_header.second], _MODULE_SYMBOLS),
            )
    if kind_id == PARSED_INSTRUCTION_KIND_RET:
        return _rets_emit_return_terminator_indexed(
            func,
            kernel=kernel,
            type_id=header.second,
            value_ref=header.third,
            module_symbols=_MODULE_SYMBOLS,
        )
    if kind_id == PARSED_INSTRUCTION_KIND_BR_COND:
        return _terms_emit_cond_branch_terminator_indexed(
            func,
            kernel=kernel,
            block_id=block_id,
            condition_ref=header.third,
            true_target_id=header.fourth,
            false_target_id=span.first,
            module_symbols=_MODULE_SYMBOLS,
            next_block_id=next_block_id,
            direct_targets=direct_targets,
        )
    if kind_id == PARSED_INSTRUCTION_KIND_BR:
        return _terms_emit_branch_terminator(
            func,
            source_block=kernel.block_names[block_id],
            target=kernel.block_names[header.fourth],
            module_symbols=_MODULE_SYMBOLS,
            falls_through=header.fourth == next_block_id,
        )
    if kind_id == PARSED_INSTRUCTION_KIND_RET_VOID:
        return _terms_emit_epilogue(func)
    if kind_id == PARSED_INSTRUCTION_KIND_UNREACHABLE:
        return _terms_emit_unreachable_terminator()
    if kind_id == PARSED_INSTRUCTION_KIND_SWITCH:
        return _terms_emit_switch_terminator_indexed(
            func,
            kernel=kernel,
            block_id=block_id,
            value_type_id=header.second,
            value_ref=header.third,
            default_target_id=header.fourth,
            case_start=span.second,
            case_count=span.third,
            module_symbols=_MODULE_SYMBOLS,
        )
    kind = PARSED_INSTRUCTION_KINDS[kind_id]
    raise BackendUnavailable(
        f"self backend hit unknown terminator kind in {func.name!r}/"
        f"{kernel.block_names[block_id]!r}: {kind}"
    )


def _emit_indexed_terminator(
    func: ParsedFunction,
    block: ParsedBlock,
    term: ParsedInstr | None,
    use_value_id: int,
) -> list[str]:
    kernel = get_indexed_function_kernel(func)
    block_id = kernel.block_id(block.name)
    return _emit_indexed_terminator_core(
        func,
        kernel,
        block_id,
        term,
        use_value_id,
    )


def _emit_dense_indexed_terminator(
    func: ParsedFunction,
    kernel: IndexedFunctionKernel,
    block_id: int,
    use_value_id: int,
    next_block_id: int = -1,
    direct_targets: bool = False,
) -> list[str]:
    return _emit_indexed_terminator_core(
        func,
        kernel,
        block_id,
        None,
        use_value_id,
        next_block_id,
        direct_targets,
    )


# A conditional branch (b.cond, cbz, cbnz) reaches +/-1 MiB, i.e. 262144
# instructions, and the encoder has no branch relaxation.  Functions whose IR
# is at most this many instructions stay far inside that range: measured
# emission is about three machine instructions per IR instruction, and this
# bound allows thirty-two.
_DIRECT_BRANCH_TARGET_IR_LIMIT = 8192


def _direct_branch_targets_in_range(kernel: IndexedFunctionKernel) -> bool:
    total = 0
    block_id = 0
    while block_id < len(kernel.block_names):
        block: CompilerInt4 = kernel.block_fact(block_id)
        total += block.second + 1
        if total > _DIRECT_BRANCH_TARGET_IR_LIMIT:
            return False
        block_id += 1
    return True


def _emit_dense_indexed_function_blocks(
    func: ParsedFunction,
    kernel: IndexedFunctionKernel,
    stack_map_plan: FunctionStackMapPlan,
    native_sink: _NativeAArch64Emission | None = None,
    debug_plan: DebugFunctionPlan | None = None,
) -> list[str]:
    """Emit the packed AArch64 path without dynamic callback adapters."""

    records = stack_map_plan.packed_records
    if records is None:
        raise BackendUnavailable("packed AArch64 emit requires packed stack maps")
    # The build/emit/close path keeps these owned arenas stable during emission.
    # Prove their concrete scalar projection once, not at every call safepoint.
    # Synthetic/subclass owners keep their original method calls and failures.
    reload_spans = None
    if (
        type(stack_map_plan) is FunctionStackMapPlan
        and type(records) is PackedPlannedSafepoints
        and type(records.spans) is CompilerIntArena
        and type(records.labels) is list
        and len(records.spans) == 4 * len(records.labels)
        and stack_map_plan.target == "aarch64-darwin"
        and type(native_sink) is _NativeAArch64Emission
        and type(native_sink.fragments) is AArch64EmissionFragments
        and type(native_sink.fragments.spans) is CompilerRecordSpanArena
        and type(native_sink.fragments.records) is CompilerIntArena
        and type(native_sink.fragments.cursor) is CompilerIntArena
        and not native_sink.fragments.closed
        and not native_sink.fragments.spans.closed
    ):
        reload_spans = records.spans
    lines: list[str] = []
    # Empty instructions share invocation-local scratch. Replace a nonempty
    # batch only after both label and reload passes have consumed its IDs.
    suffix_records: list[int] = []
    layout_count = len(kernel.block_layout_ids)
    block_position = 0
    block_count = layout_count if layout_count else len(kernel.block_names)
    # The native owner consumes labels, not assembly formatting. Keep their
    # existing typed path instead of rendering and reparsing a label line at
    # every block in the unoptimized path. Optimized module passes require
    # inter-block EMPTY events for their original event-distance semantics.
    # Custom sinks/builders retain their append callbacks and exact text.
    native_block_labels = (
        type(native_sink) is _NativeAArch64Emission
        and type(native_sink.builder) is AArch64ModuleBuilder
        and not native_sink.collecting_optimized
    )
    direct_events = (reload_spans is not None and native_sink.collecting_optimized
                     and native_sink._capture_ranges)
    direct_targets = _direct_branch_targets_in_range(kernel)
    while block_position < block_count:
        block_id = (
            kernel.block_layout_ids.get_unchecked(block_position)
            if layout_count
            else block_position
        )
        block_name = kernel.block_names[block_id]
        if direct_events:
            if block_position:
                native_sink.append_empty()
            native_sink.append_label(_block_label(func.name, block_name))
        elif native_block_labels:
            native_sink.builder.append_label(_block_label(func.name, block_name))
        elif block_position == 0:
            if native_sink is None:
                lines.append(_block_label(func.name, block_name) + ":")
            else:
                native_sink.append(_block_label(func.name, block_name) + ":")
        else:
            if native_sink is None:
                lines.append("")
            else:
                native_sink.append("")
            if native_sink is None:
                lines.append(_block_label(func.name, block_name) + ":")
            else:
                native_sink.append(_block_label(func.name, block_name) + ":")
        if native_sink is None:
            stack_map_plan.append_packed_entry_lines(lines, block_id)
        elif records.entry_route_spans.get_unchecked(block_id * 2 + 1):
            # Empty routes publish no records. Avoid creating and walking an
            # empty fragment at each block boundary in the native path.
            fragment: CompilerInt2 = native_sink.fragments.new_fragment()
            stack_map_plan.append_packed_entry_span(
                native_sink.fragments, fragment, block_id,
            )
            native_sink.publish_fragment(fragment)

        block: CompilerInt4 = kernel.block_fact(block_id)
        error_span = kernel.inline_error_edge_span(block_id)
        error_edge_offset = 0
        next_trigger = -1
        route_instruction = -1
        suffix_route_index = 0
        suffix_route_end = 0
        span_offset = block_id * 2
        suffix_route_start = records.suffix_route_spans.get_unchecked(span_offset)
        suffix_route_count = records.suffix_route_spans.get_unchecked(
            span_offset + 1
        )
        if suffix_route_start >= 0:
            suffix_route_index = suffix_route_start
            suffix_route_end = suffix_route_start + suffix_route_count

        instruction_index = 0
        while instruction_index < block.second:
            instruction_id = block.first + instruction_index
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(
                instruction_id
            )
            kind_id = metadata.first
            if kind_id in _INDEXED_FIXED_PAYLOAD_KIND_IDS and metadata.second >= 0:
                instruction_data = metadata.second
            else:
                instruction_data = kernel.instruction_data(
                    block_id,
                    instruction_index,
                )
            if debug_plan is not None:
                marker = debug_plan.mark(block_id, instruction_index)
                if native_sink is None:
                    lines.append(marker)
                else:
                    native_sink.append(marker)
            parts = _emit_dense_indexed_instruction_parts(
                func,
                kernel,
                block_id,
                instruction_index,
                instruction_id,
                kind_id,
                instruction_data,
                bool(metadata.third),
            )
            while suffix_route_index < suffix_route_end:
                route_scalar = suffix_route_index * 3
                if route_instruction < 0:
                    route_instruction = records.suffix_routes.get_unchecked(
                        route_scalar + 1
                    )
                if route_instruction > instruction_index:
                    break
                if route_instruction == instruction_index:
                    suffix_records.append(
                        records.suffix_routes.get_unchecked(route_scalar + 2)
                    )
                suffix_route_index += 1
                route_instruction = -1
            # A call safepoint is recorded at the return address (a stack walk
            # finds it there), so its label precedes the call's result moves;
            # its reloads still follow them.
            if not suffix_records:
                if native_sink is None:
                    lines.extend(parts)
                else:
                    native_sink.extend(parts)
            else:
                split = _after_last_call_part(parts)
                if native_sink is None:
                    lines.extend(parts[:split])
                    for record_index in suffix_records:
                        lines.append(stack_map_plan.packed_record_label_line(record_index))
                    lines.extend(parts[split:])
                    for record_index in suffix_records:
                        lines.extend(stack_map_plan.packed_record_reload_lines(record_index))
                else:
                    if direct_events:
                        native_sink._capture_range(parts, 0, split)
                        for record_index in suffix_records:
                            native_sink.append_label(records.label(record_index))
                        native_sink._capture_range(parts, split, len(parts))
                    else:
                        native_sink.extend(parts[:split])
                        for record_index in suffix_records:
                            fragment: CompilerInt2 = native_sink.fragments.new_fragment()
                            stack_map_plan.append_packed_label_span(
                                native_sink.fragments, fragment, record_index,
                            )
                            native_sink.publish_fragment(fragment)
                        native_sink.extend(parts[split:])
                    for record_index in suffix_records:
                        if reload_spans is not None and not reload_spans.get_unchecked(record_index * 4 + 3):
                            continue
                        fragment: CompilerInt2 = native_sink.fragments.new_fragment()
                        stack_map_plan.append_packed_reload_span(
                            native_sink.fragments, fragment, record_index,
                        )
                        native_sink.publish_fragment(fragment)
                if direct_events:
                    suffix_records.clear()
                else:
                    suffix_records = []
            while error_edge_offset < error_span.second:
                edge_id = error_span.first + error_edge_offset
                if next_trigger < 0:
                    next_trigger = kernel.inline_error_edge_trigger(edge_id)
                if next_trigger > instruction_index:
                    break
                if next_trigger < instruction_index:
                    raise BackendUnavailable(
                        "inline error edges are not trigger-ordered"
                    )
                if native_sink is None:
                    lines.extend(
                        _emit_dense_indexed_error_edge(
                            func,
                            kernel,
                            edge_id,
                            None,
                            True,
                        )
                    )
                else:
                    native_sink.extend(
                        _emit_dense_indexed_error_edge(
                            func,
                            kernel,
                            edge_id,
                            None,
                            True,
                        )
                    )
                error_edge_offset += 1
                next_trigger = -1
            instruction_index += 1

        if error_edge_offset != error_span.second:
            raise BackendUnavailable(
                "inline error edge trigger exceeds source block"
            )

        if debug_plan is not None:
            marker = debug_plan.mark(block_id, -1)
            if native_sink is None:
                lines.append(marker)
            else:
                native_sink.append(marker)
        if native_sink is None:
            stack_map_plan.append_packed_terminator_lines(lines, block_id)
        elif records.terminator_route_spans.get_unchecked(block_id * 2 + 1):
            fragment: CompilerInt2 = native_sink.fragments.new_fragment()
            stack_map_plan.append_packed_terminator_span(
                native_sink.fragments, fragment, block_id,
            )
            native_sink.publish_fragment(fragment)
        terminator_use_id = -1
        if block.third:
            terminator_use_id = block.fourth
        next_block_id = -1
        if block_position + 1 < block_count:
            next_block_id = (
                kernel.block_layout_ids.get_unchecked(block_position + 1)
                if layout_count
                else block_position + 1
            )
        if native_sink is None:
            lines.extend(
                _emit_dense_indexed_terminator(
                    func,
                    kernel,
                    block_id,
                    terminator_use_id,
                    next_block_id,
                    direct_targets,
                )
            )
        else:
            native_sink.extend(
                _emit_dense_indexed_terminator(
                    func,
                    kernel,
                    block_id,
                    terminator_use_id,
                    next_block_id,
                    direct_targets,
                )
            )
        block_position += 1
    # Defer construction as well as placement: producer records and line
    # placeholders must enter their streams in the same final order. Reuse
    # the kernel's edge IDs instead of building a second cold line container.
    if len(kernel.error_edge_scalars):
        if debug_plan is not None:
            marker = debug_plan.mark_location(None)
            if native_sink is None:
                lines.append(marker)
            else:
                native_sink.append(marker)
        block_position = 0
        while block_position < block_count:
            block_id = (
                kernel.block_layout_ids.get_unchecked(block_position)
                if layout_count
                else block_position
            )
            cold_span = kernel.inline_error_edge_span(block_id)
            edge_offset = 0
            while edge_offset < cold_span.second:
                if native_sink is None:
                    lines.extend(_terms_emit_inline_error_stub_indexed(
                        func, kernel, cold_span.first + edge_offset,
                    ))
                else:
                    native_sink.extend(_terms_emit_inline_error_stub_indexed(
                        func, kernel, cold_span.first + edge_offset,
                    ))
                edge_offset += 1
            block_position += 1
    return lines


if sys.implementation.name == "cpython":
    from .self_backend_aarch64_host_flat_sequence import register_flat_methods, install_private_sink_bulk
    install_private_sink_bulk(_NativeAArch64Emission)
    register_flat_methods(_NativeAArch64Emission, (
        "__init__", "finish_optimized_instructions", "publish_fragment", "close",
        "_capture_direct_host", "_capture_line", "_capture_event", "append", "extend",
        "_capture_range",
        "_bind_shared_direct_capture", "_publish_shared_direct", "release_captured_function",
        "append_empty", "append_label", "append_code_directive",
    ))
    register_flat_methods(FunctionStackMapPlan, ("append_packed_label_span",))
    register_flat_methods(sys.modules[__name__], (
        "_emit_prepared_aarch64_darwin_lines_active",
        "_emit_prepared_aarch64_darwin_lines", "emit_aarch64_darwin_indexed_transport",
        "append_copied_semantic_instruction", "append_semantic_event",
        "compact_aarch64_frame", "build_stack_map_plans", "build_function_stack_map_plan",
        "plan_aarch64_tail_calls", "note_aarch64_reload_destinations", "allocate_aarch64_block_registers",
        "plan_aarch64_madd_fusions", "plan_aarch64_canonical_error_fallthroughs", "_emit_function",
    ))
