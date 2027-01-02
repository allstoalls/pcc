from __future__ import annotations

"""The order in which the blocks of a machine function lie in memory.

A compiled Python function checks each fallible call, and what follows a
failed check takes more room than the call. Between the other blocks that code
keeps the ones that run apart, so that they fill the instruction cache with
bytes nobody executes. The blocks that a normal run enters come first and the
others after them. In both parts a block is followed by one that it goes on to,
as long as one is left, so that most ways through need no jump.
"""

from pcc.ir.ir import UNLIKELY_BLOCK

from .self_backend_ir import (
    PARSED_INSTRUCTION_KIND_BINOP as BINOP,
    PARSED_INSTRUCTION_KIND_BR as BR,
    PARSED_INSTRUCTION_KIND_BR_COND as BR_COND,
    PARSED_INSTRUCTION_KIND_CALL as CALL,
    PARSED_INSTRUCTION_KIND_ICMP as ICMP,
    PARSED_INSTRUCTION_KIND_LOAD as LOAD,
    PARSED_INSTRUCTION_KIND_RET as RET,
    PARSED_INSTRUCTION_KIND_RET_VOID as RET_VOID,
    PARSED_INSTRUCTION_KIND_SYSCALL6 as SYSCALL,
    PARSED_INSTRUCTION_KIND_UNREACHABLE as UNREACHABLE,
    _interned_operands,
)
from .self_backend_kernel import IndexedFunctionKernel
from .self_backend_value_arena import CompilerInt4

# What runs only when something failed, when a thread has to stop, or for an
# argument that is not plainly of its parameter's type.
_COLD_CALLS = (
    "pcc_gc_safepoint", "pcc_thread_safepoint", "pcc_thread_safepoint_gate", "pcc_thread_safepoint_turn", "pcc_platform_abort", "py_current_exception",
    "py_param_annotation_check", "pcc_gc_clear_owned_root",
)
_COLD_CALL_PREFIXES = ("py_raise", "py_exc_append_", "py_exc_new", "py_cleanup_")


def _calls_the_unlikely(kernel: IndexedFunctionKernel, block) -> bool:
    for operation in block.instructions:
        if operation.kind != CALL:
            continue
        metadata: CompilerInt4 = kernel.instruction_metadata_by_id(operation.instruction_id)
        header: CompilerInt4 = kernel.call_header(metadata.second)
        if header.third & 1:
            continue
        callee = kernel.call_texts[header.second]
        if callee in _COLD_CALLS or callee.startswith(_COLD_CALL_PREFIXES):
            return True
    return False


# What a function calls to let go of what it holds and to name the place that an
# error passed, and to raise one.
_ENDING_CALLS = (
    "py_recursion_leave", "py_decref", "pcc_gc_clear_root", "pcc_gc_clear_owned_root", "pcc_gc_release",
    "pcc_gc_release_known",
    "py_current_exception", "py_tls_exc_swap_slot", "py_err_occurred", "py_clear_exception", "py_raise",
    "py_exc_append_current_frame", "py_exc_append_frame_carets",
)
_ENDING_CALL_PREFIXES = ("py_cleanup_",)


def ending_blocks(kernel: IndexedFunctionKernel, blocks) -> list[bool]:
    """Which blocks have nothing ahead but the end of the function.

    From there it runs none of the program's code but the finalizers of what
    it lets go of. A pointer that is left in the frame can keep an object for
    a collection in that time, and no longer: the frame is gone after it.
    """
    ending = [_calls_only_to_end(kernel, block) for block in blocks]
    changed = True
    while changed:
        changed = False
        for block in reversed(blocks):
            if (ending[block.block_id]
                    and not (all(ending[successor] for successor in block.successors)
                             and all(ending[leave.target] for leave in block.exits))):
                ending[block.block_id] = False
                changed = True
    return ending


def _calls_only_to_end(kernel: IndexedFunctionKernel, block) -> bool:
    for operation in block.instructions:
        if operation.kind == SYSCALL:
            return False
        if operation.kind != CALL:
            continue
        metadata: CompilerInt4 = kernel.instruction_metadata_by_id(operation.instruction_id)
        header: CompilerInt4 = kernel.call_header(metadata.second)
        if header.third & 1:
            return False
        callee = kernel.call_texts[header.second]
        if callee not in _ENDING_CALLS and not callee.startswith(_ENDING_CALL_PREFIXES):
            return False
    return True


def unlikely_blocks(kernel: IndexedFunctionKernel, blocks) -> list[bool]:
    """Which blocks a normal run does not enter.

    A block is unlikely when its name says so, when it calls something that
    is, when it cannot end, when all that it goes on to is, or when all ways
    to it are. An inline error edge is never taken by a normal run.
    """
    unlikely = [block.terminator_kind == UNREACHABLE
                or kernel.block_names[block.block_id].startswith(UNLIKELY_BLOCK)
                or _calls_the_unlikely(kernel, block) for block in blocks]
    changed = True
    while changed:
        changed = False
        for block in reversed(blocks):
            if (not unlikely[block.block_id] and block.successors
                    and all(unlikely[successor] for successor in block.successors)):
                unlikely[block.block_id] = changed = True
    entered = [False] * len(blocks)
    waiting = [0] if blocks and not unlikely[0] else []
    while waiting:
        block_id = waiting.pop()
        if not entered[block_id]:
            entered[block_id] = True
            for successor in blocks[block_id].successors:
                if not unlikely[successor] and not entered[successor]:
                    waiting.append(successor)
    return [not normal for normal in entered]


# How a block that returns soon does it.
_GOES_ON, _RETURNS, _CALLS_SLOW_PATH = 0, 1, 2
# More instructions than these are work, not giving up.
_FEW = 3


def _ways_out(kernel: IndexedFunctionKernel, blocks) -> list[int]:
    """For each block, whether it does next to nothing but return, leave the work to another function, or call an outlined slow path."""
    ways = [_GOES_ON] * len(blocks)
    for block in blocks:
        if block.terminator_kind in (RET, RET_VOID) and len(block.instructions) <= _FEW:
            ways[block.block_id] = _RETURNS
            for operation in block.instructions:
                if operation.kind == CALL:
                    metadata: CompilerInt4 = kernel.instruction_metadata_by_id(operation.instruction_id)
                    header: CompilerInt4 = kernel.call_header(metadata.second)
                    if not header.third & 1 and ".slow." in kernel.call_texts[header.second]:
                        ways[block.block_id] = _CALLS_SLOW_PATH
    changed = True
    while changed:
        changed = False
        for block in reversed(blocks):
            if ways[block.block_id] == _GOES_ON and block.terminator_kind == BR and len(block.instructions) <= 1:
                # A block of no instruction gives a phi its value: a helper that was copied here returns.
                way = ways[block.successors[0]] if block.instructions else _RETURNS
                if way != _GOES_ON and all(operation.kind != CALL for operation in block.instructions):
                    ways[block.block_id] = way
                    changed = True
    return ways


def _condition(kernel: IndexedFunctionKernel, block):
    """The comparison that a block ends with, and the operation in the block that gives its left side."""
    for position in range(len(block.instructions) - 1, -1, -1):
        operation = block.instructions[position]
        if operation.result >= 0 and operation.result == block.terminator_inputs[0]:
            if operation.kind != ICMP:
                break
            test = _interned_operands(kernel.instruction_data_by_id(operation.instruction_id, block.block_id, position))
            left = kernel.value_id(str(test[3]))
            for earlier in range(position - 1, -1, -1):
                # Also one that the comparison has absorbed, which has no result of its own any more.
                if left >= 0 and kernel.defined_value_id(block.block_id, earlier) == left:
                    return test, block.instructions[earlier]
            return test, None
    return None, None


def _likely_way(kernel: IndexedFunctionKernel, test, value) -> int:
    """Which way a branch on ``test`` is likely to go: 0 if it holds, 1 if not, -1 if nothing says so."""
    if test is None:
        return -1
    predicate, _name, kind, left, right = test
    if kind.is_int and kind.width == 1:
        return -1
    right = str(right)
    if right in ("null", "0"):
        if predicate not in ("eq", "ne"):
            return {"slt": 1, "sle": 1, "sgt": 0, "sge": 0}.get(predicate, -1)
        zero = predicate == "ne"
        if value is not None and value.kind == BINOP:
            metadata: CompilerInt4 = kernel.instruction_metadata_by_id(value.instruction_id)
            operation: CompilerInt4 = kernel.instruction_record(metadata.second)
            if kernel.call_texts[operation.first] == "and":
                # A flag is seldom set.
                zero = not zero
        elif value is not None and value.kind == LOAD and kind.width == 32:
            return -1
        return int(not zero)
    if right.lstrip("-").isdigit():
        return {"ult": 0, "ule": 0, "ugt": 1, "uge": 1}.get(predicate, -1)
    return {"slt": 0, "sle": 0, "ult": 0, "ule": 0, "eq": 1, "sgt": 1, "sge": 1, "ugt": 1, "uge": 1, "ne": 0}[predicate]


def _seldom(kernel: IndexedFunctionKernel, blocks) -> list[int]:
    """The successor of each two-way branch that a run seldom takes, or -1.

    Nobody has run the program, so this goes by what programs do: an outlined
    slow path is slow, a pointer is not null, a number is neither zero nor
    negative and a flag is not set, an index is in its range, two things are
    not equal, and a function that goes on has more to do than one that returns
    at once or leaves the work to another.
    """
    ways = _ways_out(kernel, blocks)
    seldom = [-1] * len(blocks)
    for block in blocks:
        if block.terminator_kind != BR_COND or block.successors[0] == block.successors[1]:
            continue
        yes, no = block.successors
        if (ways[yes] == _CALLS_SLOW_PATH) != (ways[no] == _CALLS_SLOW_PATH):
            seldom[block.block_id] = yes if ways[yes] == _CALLS_SLOW_PATH else no
            continue
        way = _likely_way(kernel, *_condition(kernel, block))
        if way >= 0:
            seldom[block.block_id] = block.successors[1 - way]
        elif (ways[yes] == _GOES_ON) != (ways[no] == _GOES_ON):
            seldom[block.block_id] = no if ways[yes] == _GOES_ON else yes
    return seldom


def ordered_blocks(kernel: IndexedFunctionKernel, blocks) -> list:
    """The blocks of a function, those of a normal run first. The first block stays the first."""
    count = len(blocks)
    unlikely = unlikely_blocks(kernel, blocks)
    seldom = _seldom(kernel, blocks)
    order: list = []
    placed = [False] * count
    if count:
        _follow(blocks, 0, unlikely, seldom, placed, order)
    for block in blocks:
        if not placed[block.block_id]:
            _follow(blocks, block.block_id, None, seldom, placed, order)
    return order


def _follow(blocks, first: int, unlikely, seldom: list, placed: list, order: list) -> None:
    """Place ``first`` and all that it reaches, without the ``unlikely``."""
    waiting = [first]
    while waiting:
        block_id = waiting.pop()
        while not placed[block_id]:
            placed[block_id] = True
            block = blocks[block_id]
            order.append(block)
            following = -1
            # The likely one goes next, or the first in source order, and the
            # others later: what was put off last is nearest.
            for successor in block.successors:
                if placed[successor] or unlikely is not None and unlikely[successor]:
                    continue
                if following < 0:
                    following = successor
                elif following == seldom[block_id] or successor != seldom[block_id] and successor < following:
                    waiting.append(following)
                    following = successor
                elif successor != following:
                    waiting.append(successor)
            if following < 0:
                break
            block_id = following
