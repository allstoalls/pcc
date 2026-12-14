"""Lower owned GC ABI short paths after precise-root planning.

The IR calls remain intact for stack-map construction. Only explicitly marked
PCC runtime clients qualify; ordinary C symbols and local definitions retain
their calls. Slow paths use the original ABI and keep a real return-PC anchor.
Mapped frame entries and leaves of marked program code emit nothing: the
stack walk roots them.
"""
from __future__ import annotations

from .self_backend_aarch64_darwin_mem import (
    emitted_memory_instruction_line,
    emitted_branch_line,
    emitted_move_register_line,
    emitted_scalar_register_line,
    emitted_scalar_immediate_line,
    emitted_addsub_immediate_line,
    emitted_compare_immediate_line,

    emitted_direct_call_line,
    emitted_fixed_instruction_line,
    emitted_global_address_lines,
)
from .self_backend_aarch64_darwin_symbols import asm_symbol_prevalidated
from .self_backend_kernel import TYPE_KIND_PTR, TYPE_KIND_VOID
from .self_backend_target_match import is_aarch64_darwin_triple


GC_ABI_MARKER = "__pcc_owned_gc_short_paths_v1"
GC_ABI_EXCLUSION_PREFIX = GC_ABI_MARKER + ".exclude."
# Program code whose executable publishes the stack-map table (see
# OwnershipLoweringMixin._mark_walked_frames).
GC_WALKED_FRAMES_MARKER = "__pcc_owned_gc_walked_frames_v1"
_LOADS = ("pcc_gc_load_ptr", "pcc_gc_load_borrowed_ptr")
_FRAME_ENTERS = (
    "pcc_gc_frame_enter", "pcc_gc_frame_enter_lifo",
    "pcc_gc_frame_enter_mapped", "pcc_gc_frame_enter_lifo_mapped",
    "pcc_gc_frame_enter_local", "pcc_gc_frame_enter_lifo_local",
    "pcc_gc_frame_enter_local_mapped", "pcc_gc_frame_enter_lifo_local_mapped",
)
_FRAME_LEAVES = (
    "pcc_gc_frame_leave", "pcc_gc_frame_leave_lifo",
    "pcc_gc_frame_leave_mapped", "pcc_gc_frame_leave_lifo_mapped",
    "pcc_gc_frame_leave_local", "pcc_gc_frame_leave_lifo_local",
    "pcc_gc_frame_leave_local_mapped", "pcc_gc_frame_leave_lifo_local_mapped",
)
_BARRIERS = ("pcc_gc_note_slot_write_barrier", "pcc_gc_note_write_barrier")
# A root store whose old and new values need no count is a plain slot write.
_STORES = ("pcc_gc_store_root",)
GC_SHORT_CALL_HELPERS = _LOADS + _FRAME_ENTERS + _FRAME_LEAVES + _BARRIERS + _STORES
# Frames of code that carries stack-map records. The precise stack walk roots
# them on every collector, so their entries register nothing.
_WALKED_FRAME_CALLS = (
    "pcc_gc_frame_enter_mapped", "pcc_gc_frame_enter_lifo_mapped",
    "pcc_gc_frame_enter_local_mapped", "pcc_gc_frame_enter_lifo_local_mapped",
    "pcc_gc_frame_leave_mapped", "pcc_gc_frame_leave_lifo_mapped",
    "pcc_gc_frame_leave_local_mapped", "pcc_gc_frame_leave_lifo_local_mapped",
)


def _flag(lines, name, module_symbols, *, acquire=False):
    symbol = asm_symbol_prevalidated(name, module_symbols)
    lines.extend(emitted_global_address_lines("x16", symbol, True))
    lines.append(emitted_memory_instruction_line('ldar', 'w17', 'x16') if acquire else emitted_memory_instruction_line('ldr', 'w17', 'x16'))


def _owned_runtime_import(callee, module_symbols) -> bool:
    # Shards retain original-module definitions as compile-time exclusions.
    # A definition in a sibling object is still not an owned runtime import.
    excluded = GC_ABI_EXCLUSION_PREFIX + callee
    return (GC_ABI_MARKER in module_symbols.internal_symbols
            and GC_ABI_MARKER in module_symbols.defined_symbols
            and callee not in module_symbols.defined_symbols
            and not (excluded in module_symbols.internal_symbols
                     and excluded in module_symbols.defined_symbols)
            and is_aarch64_darwin_triple(module_symbols.target_triple))


def gc_walked_frame_call_elided(callee, module_symbols) -> bool:
    """Whether a mapped frame entry or leave emits no code at all.

    In program code marked by the frontend, the executable publishes the
    stack-map table, the only root source of mapped frames: the runtime
    would return from these entries without registering. Precise-root
    planning has already read the call, so only its emission goes.
    """
    return (callee in _WALKED_FRAME_CALLS
            and GC_WALKED_FRAMES_MARKER in module_symbols.internal_symbols
            and GC_WALKED_FRAMES_MARKER in module_symbols.defined_symbols
            and _owned_runtime_import(callee, module_symbols))


def gc_short_call_lines(func, callee, label_serial, ret_kind, arg_kinds, module_symbols,
                        guards=None):
    """Return a guarded ABI expansion with an emission-order label serial.

    The caller reserves the serial only when this returns an expansion, not
    None. A call-record payload ID is not stable across indexed and text IR.
    """
    if not _owned_runtime_import(callee, module_symbols):
        return None
    load = callee in _LOADS
    frame = callee in _FRAME_ENTERS or callee in _FRAME_LEAVES
    barrier = callee in _BARRIERS
    store = callee in _STORES
    if not load and not frame and not barrier and not store:
        return None
    count = 2
    if callee in _FRAME_LEAVES:
        count = 1
    elif callee == "pcc_gc_note_slot_write_barrier":
        count = 3
    if (ret_kind != (TYPE_KIND_PTR if load else TYPE_KIND_VOID)
            or len(arg_kinds) != count
            or any(kind != TYPE_KIND_PTR for kind in arg_kinds)):
        return None
    if guards is not None and (store or load):
        # Leave the first occurrence inline. Discover repeats while emitting,
        # without a separate walk of the function or a plan for dead calls.
        label = guards.get(callee)
        if label is not None:
            if not label:
                label = "L" + asm_symbol_prevalidated(func.name, module_symbols)
                label += ".gc.shared." + callee
                guards[callee] = label
            return [emitted_direct_call_line(label)]
        guards[callee] = ""
    prefix = "L" + asm_symbol_prevalidated(func.name, module_symbols)
    prefix += ".gc.short." + str(label_serial)
    return _guard_body(callee, prefix, module_symbols, count, False)


def emit_shared_gc_guards(guards, module_symbols):
    """Place leaf guards in the caller's atom before its end label.

    Each BL still owns its exact stack-map return PC. No frame or nested
    call intervenes. The slow tail branch gives the runtime the same LR,
    SP, frame pointer and arguments, and the fast case returns directly.
    """
    lines = []
    for callee, label in guards.items():
        if label:
            lines.append(label + ":")
            lines.extend(_guard_body(callee, label, module_symbols, 2, True))
    return lines


def _guard_body(callee, prefix, module_symbols, count, shared):
    load = callee in _LOADS
    frame = callee in _FRAME_ENTERS or callee in _FRAME_LEAVES
    barrier = callee in _BARRIERS
    slow, done, empty = prefix + ".slow", prefix + ".done", prefix + ".empty"
    lines = []
    if callee in _STORES:
        # pcc_gc_store_root(slot=x0, value=x1) once the runtime publishes
        # pcc_gc_store_root_plain (debug cache and runtime-log fast state
        # both off): a NULL slot returns, an unchanged value returns, and
        # NULL or tagged (low bit) old and new values are a plain write,
        # exactly the function's own owner fast path for them. The function
        # does not poll on these paths. Everything else calls it.
        new_check, write = prefix + ".new", prefix + ".write"
        _flag(lines, "pcc_gc_store_root_plain", module_symbols)
        lines.append(emitted_branch_line('cbz', slow, 'w17'))
        lines.append(emitted_branch_line('cbz', done, 'x0'))
        lines.append(emitted_memory_instruction_line('ldr', 'x15', 'x0'))
        lines.append(emitted_scalar_register_line('eor', 'x17', 'x15', 'x1'))
        lines.append(emitted_branch_line('cbz', done, 'x17'))
        lines.append(emitted_branch_line('cbz', new_check, 'x15'))
        lines.append(emitted_scalar_immediate_line('and', 'x17', 'x15', 1))
        lines.append(emitted_branch_line('cbz', slow, 'x17'))
        lines.append(new_check + ":")
        lines.append(emitted_branch_line('cbz', write, 'x1'))
        lines.append(emitted_scalar_immediate_line('and', 'x17', 'x1', 1))
        lines.append(emitted_branch_line('cbz', slow, 'x17'))
        lines.append(write + ":")
        lines.append(emitted_memory_instruction_line('str', 'x1', 'x0'))
        lines.append(emitted_branch_line('b', done))
    elif load or frame:
        # These managed runtime entries poll before their bodies. A pending
        # stop must enter the original function, even on its otherwise empty path.
        # Like the IR poll (SAFEPOINT_POLL_LOAD_ORDERING), this only selects
        # that entry; the function's own poll path acquires the stop request.
        _flag(lines, "pcc_thread_stop_requested", module_symbols)
        lines.append(emitted_branch_line('cbnz', slow, 'w17'))
    if load:
        lines.append(emitted_branch_line('cbz', empty, 'x1'))
        # Preserve the runtime's slot-before-barrier-state read order. x15 is
        # ABI scratch and no call occurs while this raw value is needed.
        lines.append(emitted_memory_instruction_line('ldr', 'x15', 'x1'))
        _flag(lines, "pcc_gc_read_barrier_enabled", module_symbols)
        lines.append(emitted_branch_line('cbnz', slow, 'w17'))
        lines.extend([emitted_move_register_line('x0', 'x15'), emitted_branch_line('b', done), empty + ":", emitted_scalar_immediate_line('mov', 'x0', '', 0), emitted_branch_line('b', done)])
    elif barrier or frame:
        if barrier:
            value = "x2" if count == 3 else "x1"
            lines.extend([emitted_branch_line('cbz', done, value),
                          emitted_scalar_immediate_line('and', 'x17', value, 1),
                          emitted_branch_line('cbnz', done, 'x17')])
        if frame:
            # Configuration parsed, backend 0 and no backend-0 frame roots,
            # published by the runtime as one word.
            _flag(lines, "pcc_gc_frame_registry_inactive", module_symbols)
            lines.append(emitted_branch_line('cbz', slow, 'w17'))
        else:
            _flag(lines, "pcc_gc_config_initialized", module_symbols)
            lines.append(emitted_branch_line('cbz', slow, 'w17'))
            _flag(lines, "pcc_gc_backend_selected", module_symbols)
            lines.append(emitted_branch_line('cbnz', slow, 'w17'))
        lines.append(emitted_branch_line('b', done))
    lines.append(slow + ":")
    target = asm_symbol_prevalidated(callee, module_symbols)
    if shared:
        lines.append(emitted_branch_line("b", target))
    else:
        lines.append(emitted_direct_call_line(target))
    lines.append(done + ":")
    if shared:
        lines.append(emitted_fixed_instruction_line("ret"))
    return lines
