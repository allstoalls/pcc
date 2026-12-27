from __future__ import annotations

"""The order in which the blocks of a machine function lie in memory.

A compiled Python function checks each fallible call, and what follows a
failed check takes more room than the call. Between the other blocks that code
keeps the ones that run apart, so that they fill the instruction cache with
bytes nobody executes. The blocks that a normal run enters come first, in the
order that they had, and the others after them.
"""

from .self_backend_ir import (
    PARSED_INSTRUCTION_KIND_CALL as CALL,
    PARSED_INSTRUCTION_KIND_UNREACHABLE as UNREACHABLE,
)
from .self_backend_value_arena import CompilerInt4

# What runs only when something failed, or when a thread has to stop.
_COLD_CALLS = (
    "pcc_gc_safepoint", "pcc_thread_safepoint", "pcc_thread_safepoint_gate", "pcc_platform_abort", "py_current_exception",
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


def ordered_blocks(kernel, blocks) -> list:
    """The blocks of a function, those of a normal run first.

    A block is unlikely when it calls something that is, when it cannot end,
    or when all that it goes on to is. An inline error edge is never taken by
    a normal run. The first block stays the first.
    """
    count = len(blocks)
    unlikely = [block.terminator_kind == UNREACHABLE or _calls_the_unlikely(kernel, block) for block in blocks]
    changed = True
    while changed:
        changed = False
        for block in reversed(blocks):
            if (not unlikely[block.block_id] and block.successors
                    and all(unlikely[successor] for successor in block.successors)):
                unlikely[block.block_id] = changed = True
    normal = [False] * count
    pending = [0] if count else []
    while pending:
        block_id = pending.pop()
        if normal[block_id]:
            continue
        normal[block_id] = True
        for successor in blocks[block_id].successors:
            if not unlikely[successor] and not normal[successor]:
                pending.append(successor)
    return [block for block in blocks if normal[block.block_id]] + [block for block in blocks if not normal[block.block_id]]
