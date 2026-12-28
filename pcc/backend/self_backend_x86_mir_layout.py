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
    PARSED_INSTRUCTION_KIND_CALL as CALL,
    PARSED_INSTRUCTION_KIND_SYSCALL6 as SYSCALL,
    PARSED_INSTRUCTION_KIND_UNREACHABLE as UNREACHABLE,
)
from .self_backend_value_arena import CompilerInt4

# What runs only when something failed, when a thread has to stop, or for an
# argument that is not plainly of its parameter's type.
_COLD_CALLS = (
    "pcc_gc_safepoint", "pcc_thread_safepoint", "pcc_thread_safepoint_gate", "pcc_platform_abort", "py_current_exception",
    "py_param_annotation_check", "pcc_gc_clear_owned_root",
)
_COLD_CALL_PREFIXES = ("py_raise", "py_exc_append_", "py_exc_new", "py_cleanup_")


def _calls_the_unlikely(kernel, block) -> bool:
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


def ending_blocks(kernel, blocks) -> list[bool]:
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


def _calls_only_to_end(kernel, block) -> bool:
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


def unlikely_blocks(kernel, blocks) -> list[bool]:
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


def ordered_blocks(kernel, blocks) -> list:
    """The blocks of a function, those of a normal run first. The first block stays the first."""
    count = len(blocks)
    unlikely = unlikely_blocks(kernel, blocks)
    order: list = []
    placed = [False] * count
    if count:
        _follow(blocks, 0, unlikely, placed, order)
    for block in blocks:
        if not placed[block.block_id]:
            _follow(blocks, block.block_id, None, placed, order)
    return order


def _follow(blocks, first: int, unlikely, placed: list, order: list) -> None:
    """Place ``first`` and all that it reaches, without the ``unlikely``."""
    waiting = [first]
    while waiting:
        block_id = waiting.pop()
        while not placed[block_id]:
            placed[block_id] = True
            block = blocks[block_id]
            order.append(block)
            following = -1
            # The first in source order goes next, the others later: what was
            # put off last is nearest.
            for successor in block.successors:
                if placed[successor] or unlikely is not None and unlikely[successor]:
                    continue
                if following < 0:
                    following = successor
                elif successor < following:
                    waiting.append(following)
                    following = successor
                elif successor > following:
                    waiting.append(successor)
            if following < 0:
                break
            block_id = following
