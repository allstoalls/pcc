"""Required tail calls of functions that the typed x86-64 route leaves to the ordinary selector.

Selection writes such a call as a call, a label of its own and the epilogue, so every pass over the text sees
an ordinary return. `release_frames` then turns each of them into the epilogue and a jump.
"""
from . import BackendUnavailable
from .self_backend_aarch64_darwin_tail_calls import aarch64_tail_call_id_for_block, plan_aarch64_tail_calls
from .self_backend_kernel import IndexedFunctionKernel
from .self_backend_precise_stackmaps import build_function_stack_map_plan

_CALL = "  call "
_LABEL = ".Lpcc_tail_call_"
# No epilogue and no argument uses these two registers.
_KEPT_TARGETS = ("r11", "rax")
_REGISTERS = ("rax", "rbx", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15")


def plan_tail_calls(func, plan, globals_, globals_index, *, identity_name, windows, emit_tables):
    """Record the calls of `func` that can leave its frame. Returns its stack map plan without records for them."""
    plan_aarch64_tail_calls(func, plan, enabled=True, argument_registers=4 if windows else 6)
    if not func.aarch64_tail_call_ids or not emit_tables:
        return plan
    planned = build_function_stack_map_plan(
        func, globals_, target="x86_64-linux", identity_name=identity_name, _globals_index=globals_index,
    )
    if plan.packed_records is not None:
        plan.packed_records.close()
    return planned


class TailCallSelection:
    """The selectors of one function, with its tail calls followed by a label and the epilogue."""

    def __init__(self, func, kernel: IndexedFunctionKernel, instruction, terminator, epilogue, label_prefix):
        self.func = func
        self.kernel = kernel
        self.select_instruction = instruction
        self.select_terminator = terminator
        self.epilogue = epilogue
        self.label_prefix = label_prefix
        self.labels = {}

    def instruction(self, func, block, kernel: IndexedFunctionKernel, block_id, instruction_index, instruction_id, kind_id, data, is_volatile):
        lines = self.select_instruction(
            func, block, kernel, block_id, instruction_index, instruction_id, kind_id, data, is_volatile)
        if (instruction_index + 1 != kernel.instruction_count(block_id)
                or aarch64_tail_call_id_for_block(func, block_id) < 0):
            return lines
        position = len(lines) - 1
        while position >= 0 and not lines[position].startswith(_CALL):
            position -= 1
        if position < 0:
            raise BackendUnavailable(f"x86_64 self backend found no call to turn into a jump in {func.name!r}")
        label = self.label_prefix + str(block_id) + ":"
        self.labels[label] = True
        # The result stays in its register: nothing after the call belongs to this frame.
        return lines[:position + 1] + [label]

    def terminator(self, func, block, term):
        if aarch64_tail_call_id_for_block(func, self.kernel.block_id(block.name)) >= 0:
            return self.epilogue(func)
        return self.select_terminator(func, block, term)


def tail_call_label_prefix(plan):
    """A name of this function's labels that no other function of the module has."""
    return _LABEL + plan.end_label.rsplit("_", 1)[1] + "_"


def release_frames(func, lines, labels):
    """`call target; label; epilogue; ret` becomes `epilogue; jmp target` for each of the labels."""
    released = []
    found = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        if line not in labels:
            released.append(line)
            index += 1
            continue
        end = index + 1
        while end < len(lines) and lines[end].startswith("  ") and lines[end] != "  ret":
            end += 1
        if not released or not released[-1].startswith(_CALL) or end == len(lines) or lines[end] != "  ret":
            raise BackendUnavailable(f"x86_64 self backend cannot release the frame of a tail call in {func.name!r}")
        target = released.pop()[len(_CALL):]
        if "[" in target or target in _REGISTERS and target not in _KEPT_TARGETS:
            # The epilogue restores this register, or removes this slot.
            released.append("  mov r11, " + target)
            target = "r11"
        released.extend(lines[index + 1:end])
        released.append("  jmp " + target)
        found += 1
        index = end + 1
    if found != len(labels):
        raise BackendUnavailable(f"x86_64 self backend lost a tail call in {func.name!r}")
    return released
